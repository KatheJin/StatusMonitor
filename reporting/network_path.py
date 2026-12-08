"""Opt-in, low-cadence HEAD observations from a single explicitly approved vantage."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from urllib.parse import urlsplit

from reporting.host_monitor import writer_lock
from reporting.host_history import ROOT, stamp
from reporting.provider import strict_object
from reporting.signals import OUTCOMES, moment
from reporting import windows_script as ps

VERSION = "network-path-v1"
APP_ID = 0x534D5041
ROLES = {"target", "control", "context"}
ZONES = {"loopback", "docker", "gateway", "lan", "external"}
FIELDS = ("http_code", "time_namelookup", "time_connect", "time_appconnect", "time_pretransfer",
          "time_starttransfer", "time_total", "local_ip", "remote_ip")
STAGES = ("dns_ms", "tcp_ms", "tls_ms", "first_byte_ms", "elapsed_ms")


def vantage():
    if sys.platform == "win32":
        return "windows"
    return "docker" if Path("/.dockerenv").is_file() else "host"


def validate_plan(plan):
    if (set(plan) != {"version","monitor","revision","vantage","endpoints"} or plan["version"] != VERSION
            or plan["vantage"] != vantage()
            or any(type(plan[k]) is not int or not 0 < plan[k] <= 2**31-1 for k in ("monitor","revision"))):
        raise ValueError("Unsupported plan identity.")
    endpoints = plan["endpoints"]
    if not isinstance(endpoints, dict) or not set(endpoints) <= ROLES or "target" not in endpoints:
        raise ValueError("Expected one explicit target and optional control/context.")
    hosts = {}
    for role, e in endpoints.items():
        if set(e) != {"zone","url"} or e["zone"] not in ZONES or not isinstance(e["url"], str):
            raise ValueError("Invalid endpoint.")
        raw = e["url"]
        if len(raw)>384 or not re.fullmatch(r"https?://[A-Za-z0-9._~\[\]:/-]+", raw):
            raise ValueError("Only plain HTTP health paths are supported.")
        url = urlsplit(raw)
        host = url.hostname
        if not host or url.port == 0 or ".." in url.path or url.netloc.endswith(":"):
            raise ValueError("Invalid endpoint.")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
            if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                       for part in host.split(".")):
                raise ValueError("Invalid DNS name.") from None
        hosts[role] = str(ip) if ip else "127.0.0.1" if host=="localhost" else host
        if ip and (ip.is_multicast or ip.is_unspecified):
            raise ValueError("An individual endpoint is required.")
        if e["zone"]=="loopback" and not (host=="localhost" or ip and ip.is_loopback):
            raise ValueError("Loopback identity mismatch.")
        if e["zone"]=="docker" and (plan["vantage"]!="docker" or
                                     (ip and ip.is_global) or (not ip and "." in host)):
            raise ValueError("Docker-local requires a container vantage.")
        if e["zone"]=="external" and (host=="localhost" or ip and not ip.is_global):
            raise ValueError("A local address cannot verify an external path.")
        if e["zone"]=="gateway" and not (ip and ip.is_private and not ip.is_loopback):
            raise ValueError("Supply an explicitly verified private gateway address.")
    if "control" in hosts and (hosts["target"]==hosts["control"] or
                               endpoints["control"]["zone"]!=endpoints["target"]["zone"]):
        raise ValueError("A control needs a different host in the declared target scope.")
    normalized = json.dumps(plan,sort_keys=True,separators=(",",":")).encode()
    return sha256(normalized).hexdigest()


def physical_route(local, remote):
    """Socket source plus the current Windows route, checked after the attempt."""
    if sys.platform != "win32" or not local or not remote:
        return None
    try:
        local, remote = ipaddress.ip_address(local), ipaddress.ip_address(remote)
    except ValueError:
        return None
    if local.is_loopback or remote.is_loopback or local.version != remote.version:
        return None
    value = ps.output("path-adapter.ps1", {"LocalAddress": str(local), "RemoteAddress": str(remote)}, 5).strip()
    if value and not re.fullmatch(rb"nic-[0-9a-f]{12}", value):
        raise ps.ScriptFailure("data_parse_failed")
    return value.decode("ascii") if value else None


def interpret(url, rc, raw):
    """curl milestones for one fresh request. Only completed phases carry durations."""
    items = raw.decode("ascii").split("|")
    if len(items) != len(FIELDS):
        raise ValueError("Incomplete measurement.")
    status = int(items[0])
    if status != 0 and not 100 <= status <= 599:
        raise ValueError("Invalid response status.")
    dns, tcp, tls, ready, first, total = map(float,items[1:7])
    if not all(math.isfinite(v) and 0 <= v <= 12 for v in (dns,tcp,tls,ready,first,total)):
        raise ValueError("Invalid timing.")
    known = {k:None for k in STAGES}
    known["elapsed_ms"] = round(total*1000,3)
    try:
        ipaddress.ip_address(urlsplit(url).hostname)
        literal = True
    except ValueError:
        literal = False
    if not literal and dns>0 and rc!=6 and (tcp>0 or rc==7 or rc==0):
        known["dns_ms"] = round(dns*1000,3)
    for stage, end, start in (("tcp_ms",tcp,dns),("tls_ms",tls,tcp),("first_byte_ms",first,ready)):
        if end>0 and end>=start and (stage=="tcp_ms" or start>0):
            known[stage] = round(1000*(end-start),3)
    if rc==0 and status>=200:
        outcome = "http_ok" if status<300 else "http_redirect" if status<400 else "http_status_error"
    else:
        outcome = {6:"dns_failure",7:"tcp_failure",35:"tls_failure",60:"tls_failure",28:"request_timeout",
                   52:"protocol_error",56:"protocol_error"}.get(rc)
    return outcome, status or None, known, items[-2:]


def measure(endpoint, map_route=False, *, resolved_ipv4=None, proxy=None, source_ipv4=None):
    started = datetime.now(timezone.utc)
    empty = dict(outcome=None,status=None,timings=dict.fromkeys(STAGES),adapter=None,reason="unavailable")
    try:
        tool = shutil.which("curl.exe" if sys.platform=="win32" else "curl")
        if tool is None:
            raise OSError()
        pin = []
        if resolved_ipv4 is not None:
            ip = ipaddress.IPv4Address(resolved_ipv4)
            url = urlsplit(endpoint["url"])
            if (endpoint.get("zone") != "external" or url.scheme != "https" or not ip.is_global
                    or ip.is_multicast or ip.is_reserved):
                raise ValueError("Invalid external path")
            pin = ["--resolve", f"{url.hostname}:{url.port or 443}:{ip}"]
        proxy_args = ["--noproxy", "*"]
        if source_ipv4 is not None:
            source = ipaddress.IPv4Address(source_ipv4)
            if (sys.platform != "win32" or not pin or proxy is not None or source.is_unspecified
                    or source.is_loopback or source.is_multicast or source.is_reserved):
                raise ValueError("Invalid source bind")
            proxy_args += ["--ipv4", "--interface", f"host!{source}"]
        fields = FIELDS
        if proxy is not None:
            from reporting.proxy_paths import proxy_endpoint
            scheme, port = proxy_endpoint(proxy)
            if pin:
                raise ValueError("Proxy owns target resolution")
            proxy_args = ["--noproxy", "", "--proxy", proxy]
            if scheme == "http":
                proxy_args.append("--proxytunnel")
            fields = (*FIELDS, "remote_port", "http_connect")
        result = subprocess.run([tool,"--disable","--silent","--globoff",*proxy_args,"--proto","=http,https",
                                 "--http1.1","--head","--connect-timeout","3","--max-time","5","--output",os.devnull,
                                 "--write-out","|".join("%{"+k+"}" for k in fields),*pin,"--url",endpoint["url"]],
                                timeout=7,capture_output=True,
                                env={k:os.environ[k] for k in ("PATH","SystemRoot","WINDIR","TMP","TEMP","LANG") if k in os.environ})
        end = datetime.now(timezone.utc)
        raw = result.stdout
        if proxy is not None:
            raw, remote_port, connect_code = raw.rsplit(b"|", 2)
        outcome, status, timings, (local,remote) = interpret(endpoint["url"],result.returncode,raw)
        if pin:
            # Host lookup was measured separately. The curl cache lookup is not DNS latency.
            timings["dns_ms"] = None
        # A split DNS name can resolve locally. Do not publish that connection
        # as evidence of an external path even if its HTTP response succeeded.
        wrong_pin = pin and ((not remote and status is not None) or remote and ipaddress.ip_address(remote) != ip)
        if proxy is not None:
            peer = remote == "127.0.0.1" and int(remote_port) == port
            rc = result.returncode
            # Only the local transport peer and total time can be attributed here.
            timings = {k: timings[k] if k == "elapsed_ms" else None for k in STAGES}
            if (remote and not peer) or (rc == 0 and not peer):
                sample = {**empty, "reason": "peer_unverified"}
            else:
                if scheme == "http" and int(connect_code) >= 300:
                    outcome = "proxy_rejected"
                elif rc == 7:
                    outcome = "proxy_connect_failed"
                elif rc in {5, 97}:
                    outcome = "proxy_negotiation_failed"
                elif rc == 0 and scheme == "http" and not 200 <= int(connect_code) < 300:
                    outcome = None
                origin_status = status if rc == 0 and outcome in {"http_ok", "http_redirect", "http_status_error"} else None
                sample = dict(outcome=outcome, status=origin_status,
                              timings=timings, adapter=None, proxy_peer=peer, reason=None if outcome else "unavailable")
        elif wrong_pin or (remote and endpoint.get("zone") == "external" and not ipaddress.ip_address(remote).is_global):
            sample = {**empty, "reason": "scope_mismatch"}
        elif source_ipv4 is not None and (local or status is not None) and local != str(source):
            sample = {**empty, "reason": "source_mismatch"}
        else:
            sample = dict(outcome=outcome,status=status,timings=timings,adapter=None,reason=None if outcome else "unavailable")
            if source_ipv4 is not None and result.returncode == 45:
                sample["reason"] = "source_bind_failed"
            if map_route:
                try:
                    sample["adapter"] = physical_route(local,remote)
                except ps.ScriptFailure as error:
                    sample["adapter_reason"] = str(error)
        if pin:
            sample["peer_matches_pin"] = (remote == str(ip)) if remote else None
        if source_ipv4 is not None:
            sample["source_matches_bind"] = (local == str(source)) if local else None
    except (OSError, subprocess.SubprocessError, ValueError):
        end = datetime.now(timezone.utc)
        sample = empty
    observed=datetime.now(timezone.utc)
    if not started<=end<=observed or (end-started).total_seconds()>8:
        # A suspend or backwards clock step cannot establish current reachability.
        end=observed
        started=min(started,end)
        sample={**empty,"reason":"clock_discontinuity"}
    return dict(**sample,started=stamp(started),ended=stamp(end),observed=stamp(observed))


def archive(path, plan, digest):
    """One immutable configuration per file, disjoint from the host archive."""
    path = path.resolve()
    if path.is_relative_to(ROOT) or digest != validate_plan(plan):
        raise ValueError("Invalid archive or configuration.")
    scope = json.dumps({k:plan[k] for k in ("monitor","revision","vantage")} |
                       {"zones":{k:v["zone"] for k,v in plan["endpoints"].items()}},sort_keys=True)
    db = sqlite3.connect(path,timeout=2)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            identity = db.execute("PRAGMA application_id").fetchone()[0]
            if identity==0 and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("PRAGMA user_version=1")
                db.execute("CREATE TABLE config(digest TEXT PRIMARY KEY, scope TEXT NOT NULL)")
                db.execute("INSERT INTO config VALUES (?,?)",(digest,scope))
                db.execute("CREATE TABLE attempts(seq INTEGER PRIMARY KEY, ended TEXT NOT NULL, role TEXT NOT NULL, record TEXT NOT NULL)")
                db.execute("CREATE INDEX path_end ON attempts(role,ended)")
            if (db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or
                    db.execute("PRAGMA user_version").fetchone()[0] != 1 or
                    db.execute("SELECT digest,scope FROM config").fetchall() != [(digest,scope)]):
                raise ValueError("Archive belongs to a different plan.")
        db.execute("PRAGMA journal_mode=WAL")
        return db
    except BaseException:
        db.close()
        raise


def save(db, role, sample):
    with db:
        db.execute("INSERT INTO attempts(ended,role,record) VALUES (?,?,?)",
                   (sample["ended"],role,json.dumps(sample,separators=(",",":"),allow_nan=False)))
        db.execute("DELETE FROM attempts WHERE ended<?",(stamp(moment(sample["observed"])-timedelta(days=7)),))
        db.execute("DELETE FROM attempts WHERE seq<=(SELECT max(seq)-50000 FROM attempts)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",required=True,type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview",action="store_true")
    mode.add_argument("--approve-config",help="Exact SHA-256 of the operator-approved plan")
    parser.add_argument("--history",type=Path)
    parser.add_argument("--interval",type=int,default=60)
    parser.add_argument("--cycles",type=int,help="Default: run until stopped")
    parser.add_argument("--map-route",action="store_true",help="Resolve established Windows socket addresses locally")
    args = parser.parse_args(argv)
    try:
        with args.config.open("rb") as f:
            raw=f.read(4097)
        if len(raw)>4096:
            raise ValueError()
        plan=json.loads(raw,object_pairs_hook=strict_object)
        digest=validate_plan(plan)
        if args.preview:
            print(json.dumps(dict(version=VERSION,vantage=plan["vantage"],roles=list(plan["endpoints"]),
                                  approval=digest,requests=0)))
            return 0
        if (args.approve_config!=digest or not args.history or not 15<=args.interval<=3600 or
                args.cycles is not None and not 1<=args.cycles<=10000):
            raise ValueError()
        with writer_lock(args.history), closing(archive(args.history, plan, digest)) as db:
            cycles=0
            while args.cycles is None or cycles<args.cycles:
                for role,endpoint in plan["endpoints"].items():
                    save(db,role,measure(endpoint,args.map_route))
                cycles+=1
                if cycles!=args.cycles:
                    time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0
    except (OSError,ValueError,TypeError,KeyError,RecursionError,sqlite3.Error):
        parser.exit(2,"Path collector incomplete. Check private plan, authorization and archive.\n")
    return 0


if __name__=="__main__":
    sys.exit(main())
