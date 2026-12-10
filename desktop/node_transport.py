"""Authenticated, explicitly requested node operations. No shell or target fallback."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from time import monotonic, sleep
from uuid import uuid4

from reporting import remote_contract as contract
from reporting.active_network import usable_public
from reporting.observer_gateway import OBSERVER, PROTOCOL, website
from reporting.remote_observer import import_invocation

DOCUMENT = "StatusMonitor-ObserveOnce"


def validate(node):
    shared = {"id", "label", "kind"}
    if type(node) is not dict or not shared <= node.keys() or not isinstance(node["label"], str) or not node["label"].isprintable() or not 1 <= len(node["label"].strip()) <= 48:
        raise ValueError("Invalid node name")
    if not re.fullmatch("[a-f0-9]{32}", node["id"]):
        raise ValueError("Invalid node identity")
    if node["kind"] == "ssh":
        if node.keys() != shared | {"address", "login", "key"} or not usable_public(node["address"]) or not re.fullmatch("[a-z_][a-z0-9_-]{0,30}", node["login"]):
            raise ValueError("Invalid SSH endpoint")
        raw = base64.b64decode(node["key"], validate=True)
        if len(raw) != 51 or not raw.startswith(bytes.fromhex("0000000b")+b"ssh-ed25519"+bytes.fromhex("00000020")):
            raise ValueError("Invalid Ed25519 host key")
    elif node["kind"] == "ssm":
        patterns = {"region":r"[a-z]{2}-[a-z]{3,12}-[1-9]", "profile":r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}",
                    "instance":r"i-(?:[a-f0-9]{8}|[a-f0-9]{17})", "version":r"[1-9][0-9]{0,5}",
                    "hash":r"[a-f0-9]{64}", "alias":contract.ID.pattern}
        if node.keys() != shared | set(patterns) or any(not re.fullmatch(pattern,node[k]) for k,pattern in patterns.items()):
            raise ValueError("Invalid SSM deployment")
    else:
        raise ValueError("Unsupported transport")
    return node


def execute(argv, payload, timeout, env, cwd=None):
    # Two bounded readers prevent a faulty peer from filling process memory or blocking on stderr.
    from threading import Thread
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            shell=False, env=env, cwd=cwd, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    data = bytearray()
    def read():
        data.extend(proc.stdout.read(32769))
        if len(data) > 32768:
            proc.kill()
    reader = Thread(target=read, daemon=True)
    reader.start()
    try:
        if payload:
            proc.stdin.write(json.dumps(payload,separators=(",",":")).encode())
        proc.stdin.close()
        if proc.wait(timeout) != 0:
            raise OSError("Node command unavailable")
        reader.join(1)
        if reader.is_alive() or len(data) > 32768:
            raise ValueError("Invalid response size")
        return json.loads(data, object_pairs_hook=contract.strict_object)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()
        reader.join(1)


def environment():
    return {k:os.environ[k] for k in ("SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","PATH") if k in os.environ}


def ssh(node, message):
    env = environment()
    binary = Path(env["SystemRoot"]) / "System32/OpenSSH/ssh.exe"
    with tempfile.TemporaryDirectory() as folder:
        hosts = Path(folder)/"hosts"
        hosts.write_text("statusmonitor-node ssh-ed25519 " + node["key"] + "\n", encoding="ascii")
        options = ["BatchMode=yes","StrictHostKeyChecking=yes","HostKeyAlias=statusmonitor-node",
                   'UserKnownHostsFile="'+hosts.as_posix()+'"',"GlobalKnownHostsFile=none","UpdateHostKeys=no",
                   "HostKeyAlgorithms=ssh-ed25519","PreferredAuthentications=publickey","IdentityFile=none",
                   "ForwardAgent=no","ClearAllForwardings=yes","PermitLocalCommand=no","ConnectTimeout=5",
                   "ConnectionAttempts=1"]
        argv = [str(binary),"-F","none","-T","-x",*["-o"+o for o in options],
                "-l",node["login"],node["address"],"statusmonitor-observe-v1"]
        return execute(argv, message, 27, env)


def aws(node, args):
    from ctypes import create_unicode_buffer, windll
    folder = create_unicode_buffer(260)
    if windll.shell32.SHGetFolderPathW(None, 0x26, None, 0, folder):
        raise OSError("AWS CLI not found")
    binary = Path(folder.value)/"Amazon/AWSCLIV2/aws.exe"
    env = dict(environment(), AWS_EC2_METADATA_DISABLED="true", AWS_MAX_ATTEMPTS="1", AWS_PAGER="")
    return execute([str(binary),"ssm",*args,"--region",node["region"],"--profile",node["profile"],
                    "--endpoint-url","https://ssm."+node["region"]+".amazonaws.com","--output","json",
                    "--cli-connect-timeout","4","--cli-read-timeout","6","--no-cli-pager"],None,10,env)


def hello(node):
    validate(node)
    if node["kind"] == "ssm":
        row = aws(node,["describe-document","--name",DOCUMENT,"--document-version",node["version"]])["Document"]
        if (row["Name"],row["DocumentVersion"],row["HashType"],row["Hash"]) != (DOCUMENT,node["version"],"Sha256",node["hash"]):
            raise ValueError("Document identity mismatch")
        return {"observer":"ec2-observer","targets":{}}
    nonce = uuid4().hex
    row = ssh(node,dict(protocol=PROTOCOL,action="hello",nonce=nonce))
    contract.fields(row,"protocol nonce observer utc targets")
    if (row["protocol"],row["nonce"],row["observer"]) != (PROTOCOL,nonce,OBSERVER):
        raise ValueError("Unexpected peer")
    contract.instant(row["utc"])
    if not isinstance(row["targets"],dict) or not 1 <= len(row["targets"]) <= 16:
        raise ValueError("Invalid remote catalog")
    for alias,url in row["targets"].items():
        if not contract.ID.fullmatch(alias) or website(url) != url:
            raise ValueError("Invalid remote catalog")
    return row


def dispatch(node, ticket):
    if node["kind"] == "ssh":
        return ssh(node,dict(protocol=PROTOCOL,action="observe",ticket=ticket))
    args = ["send-command","--document-name",DOCUMENT,"--document-version",node["version"],
            "--document-hash",node["hash"],"--document-hash-type","Sha256","--instance-ids",node["instance"],
            "--parameters",json.dumps({"Ticket":[json.dumps(ticket,separators=(",",":"))]})]
    command = aws(node,args)["Command"]["CommandId"]
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",command):
        raise ValueError("Invalid dispatch receipt")
    deadline = monotonic()+32
    while monotonic() < deadline:
        sleep(1)
        try:
            row = aws(node,["get-command-invocation","--command-id",command,"--instance-id",node["instance"],"--plugin-name","observe"])
        except OSError:
            continue
        if row.get("Status") not in {"Pending","InProgress","Delayed"}:
            return import_invocation(ticket,row,command,node["instance"],node["version"])
    raise TimeoutError("Remote receipt unconfirmed")
