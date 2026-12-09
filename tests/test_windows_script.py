"""Standard-library tests also run on the Windows CI runner."""
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
import unittest
from unittest.mock import patch

from reporting import windows_script as ps


class InvocationTests(unittest.TestCase):
    def test_fixed_host_file_parameters_and_minimal_environment(self):
        environment = {"SystemRoot": "Windows", "API_KEY": "fixture", "PSModulePath": "fixture",
                       "PSExecutionPolicyPreference": "Bypass", "SM_COLLECTOR_FILE": "other.ps1"}
        with patch.dict(os.environ, environment, clear=True):
            command, env = ps.invocation("path-adapter.ps1", {"LocalAddress": "literal;fixture"})
        self.assertEqual(Path(command[0]).name, "powershell.exe")
        self.assertNotIn("literal;fixture", command[-1])
        self.assertEqual(Path(env["SM_COLLECTOR_FILE"]), ps.DIRECTORY / "path-adapter.ps1")
        self.assertEqual(set(env), {"SystemRoot", "SM_COLLECTOR_FILE", "SM_COLLECTOR_PARAMS"})
        for name, params in (("../other.ps1", {}), ("network-route.ps1", {"Command": "not allowed"})):
            with self.assertRaises(ValueError):
                ps.invocation(name, params)

    def test_restrictive_parent_process(self):
        for policy in ("Restricted", "Default", "unrecognized"):
            with self.subTest(policy=policy), patch.dict(os.environ, SystemRoot="Windows", PSExecutionPolicyPreference=policy):
                with self.assertRaises(ps.ScriptFailure):
                    ps.invocation("network-route.ps1", {})
        with patch.dict(os.environ, SystemRoot="Windows", PSExecutionPolicyPreference="AllSigned"):
            _, env = ps.invocation("network-route.ps1", {})
        self.assertEqual(env["PSExecutionPolicyPreference"], "AllSigned")

    def test_timeout_denial_and_unavailable_are_safe_and_distinct(self):
        for rc, reason in ((20, "script_execution_denied"), (21, "policy_unavailable"), (22, "system_interface_unavailable")):
            with self.subTest(rc=rc), self.assertRaisesRegex(ps.ScriptFailure, "^" + reason + "$"):
                ps.check_exit(rc)
        with patch.dict(os.environ, SystemRoot="Windows"), patch.object(subprocess, "run", side_effect=
                subprocess.TimeoutExpired("private fixture", 1)), self.assertRaisesRegex(ps.ScriptFailure, "^script_timeout$"):
            ps.output("windows-samples.ps1", {}, 1)
        with self.assertRaisesRegex(ps.ScriptFailure, "^data_parse_failed$"):
            ps.decode(b"private fixture")


@unittest.skipUnless(sys.platform == "win32", "requires Windows PowerShell 5.1")
class PolicyTests(unittest.TestCase):
    def test_vpn_destination_requires_unique_source_and_strong_other_interfaces(self):
        command, env = ps.invocation("network-route.ps1", {"Mode":"vpn-destination","Address":"1.0.0.1"})
        fixtures = """
function Find-NetRoute($RemoteIPAddress) {
    [pscustomobject]@{DestinationPrefix='0.0.0.0/1';InterfaceIndex=27}
    [pscustomobject]@{IPAddress='10.72.0.2';InterfaceIndex=27}
}
function Get-NetAdapter($InterfaceIndex) {
    [pscustomobject]@{Name='VPN fixture'; InterfaceIndex=27; Status='Up'; HardwareInterface=($env:CASE -eq 'physical')}
}
function Get-NetIPAddress($AddressFamily,$IPAddress) {
    [pscustomobject]@{InterfaceIndex=27;AddressState='Preferred'}
    if ($env:CASE -eq 'duplicate') { [pscustomobject]@{InterfaceIndex=4;AddressState='Preferred'} }
}
function Get-NetIPInterface($AddressFamily,$ConnectionState) {
    [pscustomobject]@{InterfaceIndex=27; WeakHostSend='Disabled'}
    [pscustomobject]@{InterfaceIndex=4; WeakHostSend=$(if ($env:CASE -eq 'weak') {'Enabled'} else {'Disabled'})}
}
"""
        cases = ("strong", "weak", "duplicate", "physical")
        # Hosted Windows can spend >20 s in cold PowerShell / signature initialization.
        # Run the same guarded file four times in one host; keep runtime probe timeouts unchanged.
        check_cases = "foreach ($env:CASE in @('strong','weak','duplicate','physical')) {\n" + command[-1] + "\n}"
        result = subprocess.run([*command[:-1], fixtures + check_cases], env=env,
                                capture_output=True, timeout=150, check=True)
        rows = [ps.decode(line) for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(len(rows), len(cases))
        for case, row in zip(cases, rows):
            with self.subTest(case=case):
                self.assertEqual(row["address"], "1.0.0.1")
                self.assertEqual(row["index"], 27)
                self.assertEqual(row.get("source"), "10.72.0.2" if case=="strong" else None)

    def test_policy_matrix_in_one_session(self):
        # The real guard runs with mock policy cmdlets. No registry or file execution here.
        cases = [
            ("Undefined", "Undefined", "Undefined", "Undefined", "Undefined", "Restricted", 0, "RemoteSigned"),
            ("Undefined", "Undefined", "Undefined", "AllSigned", "Undefined", "AllSigned", 0, "AllSigned"),
            ("Undefined", "Undefined", "RemoteSigned", "Undefined", "AllSigned", "RemoteSigned", 0, "AllSigned"),
            ("Undefined", "Undefined", "RemoteSigned", "Restricted", "Undefined", "RemoteSigned", 20, None),
            ("Undefined", "Restricted", "RemoteSigned", "Undefined", "Undefined", "Restricted", 20, None),
            ("AllSigned", "Undefined", "RemoteSigned", "Undefined", "Undefined", "AllSigned", 0, "AllSigned"),
            ("RemoteSigned", "Undefined", "AllSigned", "Undefined", "Undefined", "RemoteSigned", 20, None),
            ("Undefined", "Unrestricted", "Undefined", "Undefined", "Undefined", "Unrestricted", 20, None),
        ]
        mock = """
function Get-ExecutionPolicy([switch]$List) {
    if (!$List) { return $script:effective }
    $i=0
    foreach ($scope in 'MachinePolicy','UserPolicy','Process','CurrentUser','LocalMachine') {
        [pscustomobject]@{Scope=$scope; ExecutionPolicy=$settings[$i]}; $i++
    }
}
function Set-ExecutionPolicy($Scope, $ExecutionPolicy, [switch]$Force) {
    if ($Scope -ne 'Process' -or $ExecutionPolicy -notin 'AllSigned','RemoteSigned') { throw 'invalid scope' }
    $script:effective = $ExecutionPolicy
}
$settings = $env:CASE_SCOPES.Split(',')
$script:effective = $settings[5]
"""
        for *settings, code, expected in cases:
            with self.subTest(settings=settings):
                shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
                                         mock + ps.POLICY_GUARD + "\n$script:effective"],
                                        env={**ps.child_env(), "CASE_SCOPES": ",".join(settings)},
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, code)
                if expected:
                    self.assertEqual(result.stdout.strip(), expected.encode())

    def test_native_signature_gate_refuses_unsigned_repository_script(self):
        # Measure the loader's verdict on a cold hosted Windows image. Short
        # diagnostic deadlines are tested separately and remain in production.
        started = monotonic()
        with patch.dict(os.environ, PSExecutionPolicyPreference="AllSigned"):
            with self.assertRaisesRegex(ps.ScriptFailure, "^script_execution_denied$"):
                ps.output("network-route.ps1", {"Mode": "route"}, 150)
        print(f"Unsigned collector denied after {monotonic() - started:.1f}s")
