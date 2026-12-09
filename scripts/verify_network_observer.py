"""Short, no-egress acceptance inside the disposable path-observer container."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import resource
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import urlsplit

from reporting import network_path as path
from reporting.local_network import diagnose
from reporting.network_fixture import Fixture, service
from reporting.active_network import resolve_a
from reporting.network_assessment import assess
from reporting.proxy_fixture import proxy_service
from reporting.proxy_paths import probe
from reporting.path_history import comparisons, read_paths


def checker_benchmark(url):
    # The SQLAlchemy models require configuration at import time. Only the
    # explicitly constructed in-memory SQLite session below is ever opened.
    for key in ("POSTGRES_USER","POSTGRES_PASSWORD","POSTGRES_DB"):
        os.environ[key]="disposable"
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.checker import run_check
    from app.models import Base, Monitor
    engine=create_engine("sqlite://")
    Base.metadata.create_all(engine)
    values={"off":[],"on":[]}
    with Session(engine) as db:
        m=Monitor(name="fixture",url=url)
        db.add(m)
        db.commit()
        assert run_check(m,db,source="automatic").is_up
        for mode in ("off","on","on","off"):
            # One overlapping short probe per block, deliberately marked as a benchmark.
            t=threading.Thread(target=path.measure,args=({"url":url+"/slow"},)) if mode=="on" else None
            if t:
                t.start()
            for _ in range(6):
                start=time.perf_counter()
                assert run_check(m,db,source="automatic").is_up
                values[mode].append((time.perf_counter()-start)*1000)
            if t:
                t.join()
    engine.dispose()
    return {k:{f"p{p}_ms":round(sorted(v)[math.ceil(len(v)*p/100)-1],2) for p in (50,95)}
            for k,v in values.items()}


def main():
    if (path.vantage()!="docker" or len(Path("/proc/net/dev").read_text().splitlines())!=3
            or "nameserver 127.0.0.1" not in Path("/etc/resolv.conf").read_text()):
        raise RuntimeError("Requires an isolated --network none container and loopback resolver.")
    assert resolve_a("no-record.invalid.")["outcome"] in {"name_not_found", "resolver_failure", "resolver_timeout"}
    with tempfile.TemporaryDirectory() as tmp, service(concurrent=True) as url:
        root=Path(tmp)
        key,cert=root/"key.pem",root/"cert.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=fixture",
                        "-addext","subjectAltName=IP:127.0.0.1,DNS:fixture.invalid","-keyout",str(key),"-out",str(cert)],
                       check=True,capture_output=True,timeout=10)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert,key)
        with service(context) as secure, socket.socket() as refused:
            refused.bind(("127.0.0.1",0))
            addresses={"ok":url,"slow":url+"/slow","http_status_error":url+"/down",
                       "request_timeout":url+"/timeout","dns_failure":"http://no-record.invalid/",
                       "tcp_failure":f"http://127.0.0.1:{refused.getsockname()[1]}","tls_failure":secure}
            results={k:path.measure({"url":v}) for k,v in addresses.items()}
            for k,r in results.items():
                assert r["outcome"]==("http_ok" if k in {"ok","slow"} else k),(k,r["outcome"])
                receipt = dict(r, quality="observed", target="fixture", zone="loopback", method="HEAD",
                               observed_utc=r["ended"])
                report = assess(dict(version="active-network-v1", id="isolated", vantage="docker",
                    profile="lab", state="completed", started=r["started"], evidence={"target":receipt}))
                expected = {"http_status_error":"http_issue", "request_timeout":"timeout_issue",
                            "dns_failure":"dns_issue", "tcp_failure":"tcp_issue", "tls_failure":"tls_issue"}.get(k)
                assert [f["rule"] for f in report["findings"]] == ([expected] if expected else [])
                assert report["root_cause"] == "unknown"
            assert results["slow"]["timings"]["first_byte_ms"]>=500
            # Trust only the disposable fixture CA for this one positive handshake.
            proc=subprocess.run(["curl","--disable","--silent","--noproxy","*","--head","--max-time","5",
                "--cacert",str(cert),"--output",os.devnull,"--write-out","|".join("%{"+k+"}" for k in path.FIELDS),
                "--url",secure],capture_output=True,check=True,timeout=7)
            outcome,_,positive,_=path.interpret(secure,proc.returncode,proc.stdout)
            assert outcome=="http_ok" and positive["tls_ms"] is not None
            # Verify the identical proxy path with the default trust store, then a fixture-only CA.
            target = f"https://fixture.invalid:{urlsplit(secure).port}/"
            real_run = subprocess.run
            def fixture_ca(args, **kwargs):
                return real_run([*args[:2], "--cacert", str(cert), *args[2:]], **kwargs)
            for scheme in ("http", "socks5h"):
                with proxy_service(scheme, secure) as proxy:
                    denied = probe("fixture", target, "loopback", scheme, proxy)
                    assert denied["outcome"] == "tls_failure" and denied["status"] is None
                with proxy_service(scheme, secure) as proxy, patch.object(subprocess, "run", fixture_ca):
                    ok = probe("fixture", target, "loopback", scheme, proxy)
                    assert ok["outcome"] == "http_ok" and ok["proxy_peer"] and ok["status"] == 200
        plan=dict(version=path.VERSION,monitor=1,revision=1,vantage="docker",endpoints={"target":{"zone":"loopback","url":url}})
        config=root/"plan.json"
        config.write_text(json.dumps(plan))
        dbpath=root/"path.db"
        assert path.main(["--config",str(config),"--approve-config",path.validate_plan(plan),
                          "--history",str(dbpath),"--cycles","1"])==0
        with closing(path.archive(dbpath,plan,path.validate_plan(plan))) as db:
            start=time.perf_counter()
            usage=resource.getrusage(resource.RUSAGE_CHILDREN)
            for _ in range(11):
                path.save(db,"target",path.measure(plan["endpoints"]["target"]))
            elapsed=time.perf_counter()-start
            later=resource.getrusage(resource.RUSAGE_CHILDREN)
        now=datetime.now(timezone.utc)
        scope=dict(monitor=1,revision=1,start=(now-timedelta(minutes=1)).isoformat(),end=now.isoformat(),snapshot_at=now.isoformat())
        _,view=read_paths(dbpath,dict(scope=scope,anchors={"events":[]}))
        assert view["endpoints"]["target"]["counts"]=={"http_ok":12}
        growth=root/"size.db"
        with closing(path.archive(growth,plan,path.validate_plan(plan))) as db:
            initial=db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
            for i in range(1024):
                t=now-timedelta(minutes=1024-i)
                row={**results["ok"],"started":path.stamp(t-timedelta(milliseconds=10)),
                     "ended":path.stamp(t),"observed":path.stamp(t)}
                path.save(db,"target",row)
        print(json.dumps(dict(classifications={k:v["outcome"] for k,v in results.items()},tls_fixture_ms=positive["tls_ms"],
                              slow_first_byte_ms=results["slow"]["timings"]["first_byte_ms"],archive_rows=12,
                              archive_bytes=dbpath.stat().st_size,mean_attempt_write_ms=round(elapsed*1000/11,2),
                              curl_cpu_ms_per_attempt=round(1000*(later.ru_utime+later.ru_stime-usage.ru_utime-usage.ru_stime)/11,2),
                              synthetic_bytes_per_added_row=(growth.stat().st_size-initial)/1024,
                              python_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                              checker_sqlite_ms=checker_benchmark(url)),indent=2))


def pair():
    if path.vantage()!="docker":
        raise RuntimeError("Use the internal Compose lab.")
    plan=dict(version=path.VERSION,monitor=1,revision=1,vantage="docker",endpoints={
        "target":{"zone":"docker","url":"http://target:8080/down"},
        "control":{"zone":"docker","url":"http://control:8080/ok"}})
    with tempfile.TemporaryDirectory() as folder:
        for port, expected in ((8080, "http_status_error"), (8081, "tcp_failure")):
            plan["endpoints"]["target"]["url"] = f"http://target:{port}/down"
            p = Path(folder) / f"{port}.db"
            with closing(path.archive(p, plan, path.validate_plan(plan))) as db:
                for role, endpoint in plan["endpoints"].items():
                    path.save(db, role, path.measure(endpoint))
            now = datetime.now(timezone.utc)
            scope = dict(monitor=1, revision=1, start=(now-timedelta(minutes=1)).isoformat(),
                         end=now.isoformat(), snapshot_at=now.isoformat())
            _, view = read_paths(p, dict(scope=scope, anchors={"events":[]}))
            pair = {r: e["latest"]["outcome"] for r, e in view["endpoints"].items()}
            assert pair == {"target": expected, "control": "http_ok"}
            assert [f["code"] for f in comparisons([view])] == ["target_failed_control_ok"]
            report = diagnose(end=now, minutes=1, path=p, monitor=1, revision=1)
            assert report["next_check"]["code"] == expected
            assert report["comparisons"] == comparisons([view])
            assert report["host"]["status"] == "not_supplied"
            print(json.dumps(pair), flush=True)


if __name__=="__main__":
    if sys.argv[1:]==["--serve-fixture"]:
        with ThreadingHTTPServer(("0.0.0.0",8080),Fixture) as server:
            server.serve_forever()
    elif sys.argv[1:]==["--pair"]:
        pair()
    else:
        main()
