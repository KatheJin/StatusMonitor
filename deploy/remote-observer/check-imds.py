"""Root-run, TCP-only acceptance. No HTTP request, token or credential retrieval."""
import errno
import socket
import subprocess
import sys


def rejected_packets(tool):
    table = subprocess.check_output(
        [tool, "-w", "3", "-nvxL", "OUTPUT", "--line-numbers"], text=True
    )
    first = next(line.split() for line in table.splitlines() if line.split()[:1] == ["1"])
    if first[3] != "REJECT":
        raise RuntimeError("Own first-position rejection rule is missing")
    return int(first[1])


def check():
    verify = ["/bin/sh", "/etc/statusmonitor-observer/imds-guard.sh", "verify"]
    subprocess.run(verify, check=True)
    for tool, address, family in [
        ("/usr/sbin/iptables", "169.254.169.254", socket.AF_INET),
        ("/usr/sbin/ip6tables", "fd00:ec2::254", socket.AF_INET6),
    ]:
        before = rejected_packets(tool)
        # No HTTP path, headers or application data are sent even on unexpected success.
        child = subprocess.check_output([
            "/usr/sbin/runuser", "-u", "sm-observer", "--", "/usr/bin/setpriv",
            "--no-new-privs", "--", "/usr/bin/env", "-i",
            "PATH=/usr/bin:/bin", sys.executable, "-I", "-S", "-c",
            "import socket,sys\ns=socket.socket(int(sys.argv[1]),socket.SOCK_STREAM)\n"
            "s.settimeout(1)\nprint(s.connect_ex((sys.argv[2],80)))\ns.close()",
            str(int(family)), address,
        ], text=True)
        rc = int(child.strip())
        if rc == 0:
            raise RuntimeError("Metadata TCP connection succeeded; stop before arming")
        if rejected_packets(tool) > before:
            print(f"{tool}: UID rule matched, TCP blocked")
        elif family == socket.AF_INET6 and rc == errno.ENETUNREACH:
            print("IPv6: rule installed, no route; packet-level enforcement unverified here")
        else:
            raise RuntimeError(f"{tool}: rejection not attributable to the UID rule")
    subprocess.run(verify, check=True)


if __name__ == "__main__":
    check()
