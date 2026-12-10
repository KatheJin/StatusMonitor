"""Disposable Linux SSH qualification. No external target measurement or deployed service."""
from contextlib import ExitStack
import getpass
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4

from desktop import node_transport
from reporting import remote_contract as contract
from reporting.observer_gateway import LOCAL, OBSERVER, PROTOCOL


def run():
    if not sys.platform.startswith("linux") or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Disposable hosted Linux runner required")
    repo=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="sm-node-check-",dir=Path.home()) as tmp, ExitStack() as cleanup:
        folder=Path(tmp)
        account=getpass.getuser()
        for name in ("host","client","other"):
            subprocess.run(["/usr/bin/ssh-keygen","-q","-t","ed25519","-N","","-f",folder/name],check=True)
        policy=folder/"policy.json"
        policy.write_text(json.dumps(dict(version=contract.VERSION,scope="external",clock_error_ms=None,
                                          targets={"fixture":"https://fixture.invalid/"})))
        # Substitute only the locations of this fixture's checkout, interpreter, policy and ledger.
        entry=(repo/"deploy/remote-observer/ssh-entry.sh").read_text().replace("cd /opt/statusmonitor-node","cd "+shlex.quote(str(repo)))
        entry=entry.replace("/opt/statusmonitor-node/venv/bin/python",shlex.quote(sys.executable)).replace(
            "/etc/statusmonitor-node/policy.json",shlex.quote(str(policy))).replace("/var/lib/statusmonitor-node/runs.db",shlex.quote(str(folder/"runs.db")))
        entry=entry.replace("PATH=/usr/bin:/bin","PATH=/usr/bin:/bin LD_LIBRARY_PATH="+shlex.quote(sysconfig.get_config_var("LIBDIR")))
        wrapper=folder/"entry"
        wrapper.write_text(entry)
        wrapper.chmod(0o700)
        authorized=folder/"authorized_keys"
        authorized.write_text('restrict,command="'+str(wrapper)+'" '+(folder/"client.pub").read_text())
        authorized.chmod(0o600)
        with socket.socket() as available:
            available.bind(("127.0.0.1",0))
            port=available.getsockname()[1]
        conf=folder/"sshd_config"
        conf.write_text(f"ListenAddress 127.0.0.1\nPort {port}\nHostKey {folder}/host\nPidFile {folder}/daemon.pid\n"
                        f"AuthorizedKeysFile {authorized}\nAllowUsers {account}\nAuthenticationMethods publickey\n"
                        "PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n"
                        "AllowTcpForwarding no\nAllowAgentForwarding no\nPermitTTY no\nStrictModes yes\nUsePAM yes\n")
        agent_sock=folder/"agent.sock"
        agent=subprocess.Popen(["ssh-agent","-D","-a",agent_sock],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        cleanup.callback(lambda:(agent.terminate(),agent.wait(timeout=5)))
        stop=time.monotonic()+5
        while not agent_sock.exists() and time.monotonic()<stop: time.sleep(.05)
        subprocess.run(["ssh-add",folder/"client"],env=dict(os.environ,SSH_AUTH_SOCK=str(agent_sock)),check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        # A distinct daemon with a private config, private host key and only a loopback listener.
        subprocess.run(["sudo","-n","/usr/sbin/sshd","-f",conf],check=True)
        def stop_fixture():
            pid=int((folder/"daemon.pid").read_text())
            cmd=Path(f"/proc/{pid}/cmdline").read_bytes()
            if str(conf).encode() not in cmd: raise RuntimeError("Fixture identity changed")
            subprocess.run(["sudo","-n","kill","-TERM",str(pid)],check=True)
        cleanup.callback(stop_fixture)
        node=dict(kind="ssh",id=uuid4().hex,label="isolated",login=account,address="1.1.1.1",
                  key=(folder/"host.pub").read_text().split()[1])
        invoke=node_transport.execute
        def loopback(argv,payload,timeout,env):
            assert argv[-2]==node["address"] and argv[-1]=="statusmonitor-observe-v1"
            argv=["/usr/bin/ssh","-p",str(port),*argv[1:-2],"127.0.0.1",argv[-1]]
            return invoke(argv,payload,timeout,dict(env,SSH_AUTH_SOCK=str(agent_sock)))
        with patch.object(node_transport,"environment",lambda:dict(SystemRoot="/unused",PATH="/usr/bin:/bin")),patch.object(node_transport,"execute",loopback):
            assert node_transport.hello(node)["targets"]=={"fixture":"https://fixture.invalid/"}
            try: node_transport.hello(dict(node,key=(folder/"other.pub").read_text().split()[1]))
            except OSError: pass
            else: raise AssertionError("Unexpected host accepted")
            # The owner catalog rejects this ticket before DNS. No target lookup or transfer occurs.
            ticket=contract.ticket("unknown","a"*64,LOCAL,OBSERVER,"external")
            try: node_transport.dispatch(node,ticket)
            except OSError: pass
            else: raise AssertionError("Out-of-catalog ticket accepted")
            assert not (folder/"runs.db").exists()
        print("PASS real loopback SSH agent authentication, pinned host identity, forced JSON health and catalog refusal")


if __name__=="__main__":
    run()
