"""Run as root only in a disposable installed lab with a loopback-only netns."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import time


KIT = Path(__file__).resolve().parents[1] / "deploy/remote-observer"
CONFIG = Path("/etc/statusmonitor-observer")
POLICY = CONFIG / "policy.json"
GRANT = Path("/run/statusmonitor-observer-armed")
LEDGER = Path("/var/lib/statusmonitor-observer/runs.db")
APP = Path("/opt/statusmonitor-observer")
PYTHON = str(APP / ".venv/bin/python")
UID_PREFIX = ["/usr/sbin/runuser", "-u", "sm-observer", "--", "/usr/bin/setpriv",
              "--no-new-privs", "--", "/usr/bin/env", "-i", "PATH=/usr/bin:/bin"]
GUARD = ["/bin/sh", str(CONFIG / "imds-guard.sh")]


def deny(args):
    if subprocess.run(args, capture_output=True, timeout=10).returncode == 0:
        raise AssertionError("Expected refusal")


def verify():
    if os.geteuid() or [name for _, name in socket.if_nameindex()] != ["lo"]:
        raise RuntimeError("Requires a disposable root, loopback-only network namespace")
    if any(os.path.lexists(p) for p in (POLICY, GRANT, LEDGER)):
        raise RuntimeError("Existing policy, arm or ledger")
    os.chdir(APP)
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    endpoints = [(socket.AF_INET, "169.254.169.254", 32), (socket.AF_INET6, "fd00:ec2::254", 128)]
    with ExitStack() as stack:
        for family, address, prefix in endpoints:
            subprocess.run(["ip", "addr", "add", f"{address}/{prefix}", "dev", "lo"], check=True)
            server = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
            server.bind((address, 80))
            server.listen()
            with socket.create_connection((address, 80), timeout=1):
                pass
        subprocess.run([*GUARD, "install"], check=True)
        subprocess.run(["python3", "-I", str(CONFIG / "check-imds.py")], check=True)
        for _, address, _ in endpoints:
            with socket.create_connection((address, 80), timeout=1):
                pass
    subprocess.run([*UID_PREFIX, PYTHON, "-B", "-E", "-s", "-c",
                    "from reporting.network_fixture import service\n"
                    "from reporting.network_path import measure\n"
                    "with service() as url:\n"
                    " for path, status in [('/ok',200),('/down',503)]:\n"
                    "  assert measure({'url':url+path,'zone':'loopback'})['status']==status"], check=True)
    policy = {"version": "remote-observer-v1", "scope": "external", "clock_error_ms": None,
              "targets": {"owned-health": "https://fixture.test/"}}
    with POLICY.open("x") as out:
        json.dump(policy, out)
    POLICY.chmod(0o644)
    policy_bytes = POLICY.read_bytes()
    other = dict(policy, targets={**policy["targets"], "other": "https://other.test/"})
    POLICY.write_text(json.dumps(other))
    deny([*GUARD, "arm"])
    POLICY.write_bytes(policy_bytes)
    POLICY.chmod(0o666)
    deny([*GUARD, "arm"])
    POLICY.chmod(0o644)
    deny([*GUARD, "consume"])
    subprocess.run([*GUARD, "arm"], check=True)
    deny([*GUARD, "arm"])
    POLICY.write_bytes(policy_bytes + b"\n")
    deny([*GUARD, "consume"])
    POLICY.write_bytes(policy_bytes)
    deny([*GUARD, "consume"])
    for age in (300, -30):
        subprocess.run([*GUARD, "arm"], check=True)
        boot, _, digest = GRANT.read_text().split()
        GRANT.write_text(f"{boot} {int(time.clock_gettime(time.CLOCK_BOOTTIME)) - age} {digest}\n")
        deny([*GUARD, "consume"])
        assert not GRANT.exists()
    subprocess.run([*GUARD, "arm"], check=True)
    subprocess.run(["ip6tables", "-I", "OUTPUT", "1", "-o", "lo", "-j", "ACCEPT"], check=True)
    deny([*GUARD, "consume"])
    subprocess.run(["ip6tables", "-D", "OUTPUT", "1"], check=True)
    deny([*GUARD, "consume"])
    deny([*UID_PREFIX, "/usr/bin/test", "-w", str(POLICY)])

    doc = json.loads((KIT / "ssm-guarded.json").read_text())
    command = "\n".join(doc["mainSteps"][0]["inputs"]["runCommand"])
    ticket = subprocess.check_output([*UID_PREFIX, PYTHON, "-B", "-E", "-s", "-m",
                                      "reporting.remote_observer", "plan", "--policy", str(POLICY),
                                      "--target", "owned-health", "--local", "local", "--remote",
                                      "ec2-observer"], text=True).strip()
    subprocess.run([*GUARD, "arm"], check=True)
    # Run both real document bodies against one grant. Bound outputs and lifetime
    # through the fixed command and the underlying one-shot observer.
    with TemporaryDirectory() as tmp:
        processes = []
        for index in range(2):
            with (Path(tmp) / str(index)).open("w") as out:
                processes.append(subprocess.Popen(["/bin/sh", "-c", command], stdout=out,
                                                   env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                                                        "SSM_Ticket": ticket}))
        codes = [proc.wait(timeout=25) for proc in processes]
        assert codes.count(0) == 1, codes
        receipt = json.loads((Path(tmp) / str(codes.index(0))).read_text())
        assert receipt["sample"]["status"] is None
        assert receipt["observer"] == "ec2-observer"
    with sqlite3.connect(LEDGER) as db:
        assert db.execute("SELECT count(*), count(receipt) FROM runs").fetchone() == (1, 1)
    print("UID rules, loopback HEAD, policy binding, expiry, failure and concurrent one-shot passed")


if __name__ == "__main__":
    verify()
