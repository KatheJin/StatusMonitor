"""Run the repository's Windows collectors as ordinary files in Windows PowerShell 5.1."""
import json
import os
from pathlib import Path
import subprocess


SCRIPTS = {
    "network-route.ps1": {"Mode", "Address"},
    "path-adapter.ps1": {"LocalAddress", "RemoteAddress"},
    "windows-samples.ps1": {"Samples", "Interval", "Stream", "NetworkCounters", "ProcessId", "BootEvents", "DiskCounters"},
}
DIRECTORY = Path(__file__).resolve().parents[1] / "scripts"
# One session for policy inspection and execution. Never evaluate file contents,
# interpolate arguments into code, or remove the downloaded-file zone marker.
POLICY_GUARD = r"""
$ErrorActionPreference = 'Stop'
try {
    $list = @(Get-ExecutionPolicy -List)
    $scopes = @('MachinePolicy','UserPolicy','Process','CurrentUser','LocalMachine')
    foreach ($scope in $scopes) {
        if (@($list | Where-Object Scope -eq $scope).Count -ne 1) { exit 21 }
    }
    $policies = @($list | ForEach-Object { [string]$_.ExecutionPolicy })
    if (@($policies | Where-Object { $_ -notin @('Undefined','Default','Restricted','AllSigned','RemoteSigned','Unrestricted','Bypass') }).Count) { exit 21 }
    if ('Restricted' -in $policies -or 'Default' -in $policies) { exit 20 }
    $required = if ('AllSigned' -in $policies) { 'AllSigned' } else { 'RemoteSigned' }
    if ((Get-ExecutionPolicy) -ne $required) {
        if (@($list | Where-Object { $_.Scope -in @('MachinePolicy','UserPolicy') -and $_.ExecutionPolicy -ne 'Undefined' }).Count) { exit 20 }
        Set-ExecutionPolicy -Scope Process -ExecutionPolicy $required -Force
        if ((Get-ExecutionPolicy) -ne $required) { exit 20 }
    }
} catch { exit 21 }
"""
BOOTSTRAP = POLICY_GUARD + r"""
try {
    $params = @{}
    $data = ConvertFrom-Json -InputObject $env:SM_COLLECTOR_PARAMS
    foreach ($p in $data.PSObject.Properties) { $params[$p.Name] = $p.Value }
    & $env:SM_COLLECTOR_FILE @params
} catch [System.Management.Automation.PSSecurityException] { exit 20 }
catch { exit 22 }
"""


class ScriptFailure(ValueError):
    """Only a fixed category crosses the subprocess boundary."""

    def __init__(self, reason):
        allowed = ("script_execution_denied", "script_timeout", "system_interface_unavailable",
                   "data_parse_failed", "policy_unavailable")
        super().__init__(reason if reason in allowed else "system_interface_unavailable")


def child_env():
    return {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "TMP", "TEMP", "LANG") if k in os.environ}


def invocation(name, params):
    if name not in SCRIPTS or not params.keys() <= SCRIPTS[name]:
        raise ValueError("Invalid collector invocation")
    env = child_env()
    root = env.get("SystemRoot")
    if not root:
        raise ScriptFailure("system_interface_unavailable")
    inherited = os.environ.get("PSExecutionPolicyPreference", "Undefined").lower()
    if inherited in ("restricted", "default"):
        raise ScriptFailure("script_execution_denied")
    if inherited == "allsigned":
        env["PSExecutionPolicyPreference"] = "AllSigned"
    elif inherited not in ("undefined", "remotesigned", "unrestricted", "bypass", ""):
        raise ScriptFailure("policy_unavailable")
    script = DIRECTORY / name
    if script.resolve() != script or not script.is_file():
        raise ScriptFailure("system_interface_unavailable")
    env.update(SM_COLLECTOR_FILE=str(script), SM_COLLECTOR_PARAMS=json.dumps(params, allow_nan=False))
    shell = Path(root) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", BOOTSTRAP], env


def check_exit(code):
    if code:
        raise ScriptFailure({20: "script_execution_denied", 21: "policy_unavailable"}.get(code, "system_interface_unavailable"))


def output(name, params, timeout):
    command, env = invocation(name, params)
    try:
        result = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise ScriptFailure("script_timeout") from None
    except PermissionError:
        raise ScriptFailure("script_execution_denied") from None
    except OSError:
        raise ScriptFailure("system_interface_unavailable") from None
    check_exit(result.returncode)
    return result.stdout


def decode(raw):
    try:
        return json.loads(raw)
    except (UnicodeError, ValueError):
        raise ScriptFailure("data_parse_failed") from None
