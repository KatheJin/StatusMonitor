"""Short Windows acceptance, no writes to the monitored stack. See docs/multisource-evidence.md."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import time
from uuid import uuid4

import httpx

from demo.incidents.fixture import local_experiment
from ml.profile_db import snapshot
from reporting.correlation import anchors
from reporting.evidence import Scope, summarize
from reporting.host import capture
from reporting.report import build
from reporting.runtime import observation
from reporting.signals import signal, write_capture
from scripts.ml_rehearsal import require, run
from scripts.shadow_lifecycle import network_overlay


def now():
    return datetime.now(timezone.utc)


def guard(client):
    """Stop issuing load on loss, a slow local API, a stale stream or a failed Shadow consumer."""
    start = time.monotonic()
    response = client.get("http://127.0.0.1:8000/db-health", timeout=.75)
    require(response.status_code == 200 and time.monotonic()-start < .75, "Production API guard tripped.")
    with snapshot() as db:
        row = db.execute("""SELECT extract(epoch FROM now()-checked_at) AS age,is_up,response_time_ms
            FROM check_results WHERE monitor_id=9 AND config_revision=1 AND source='automatic'
            ORDER BY id DESC LIMIT 1""").fetchone()
        progress = db.execute("""SELECT failures, extract(epoch FROM now()-updated_at) AS age,
            EXISTS(SELECT 1 FROM check_results c WHERE c.monitor_id=9 AND c.config_revision=1
                   AND c.source='automatic' AND c.id>p.last_check_id ORDER BY c.id OFFSET 1 LIMIT 1) AS behind
            FROM shadow.progress p WHERE monitor_id=9 AND config_revision=1 AND model_key='fixed:v1'""").fetchone()
    require(row and row["is_up"] and 0 <= row["age"] <= 125 and row["response_time_ms"] < 500,
            "Production collection guard tripped.")
    require(progress and not progress["failures"] and not progress["behind"]
            and 0 <= progress["age"] <= 125, "Shadow guard tripped.")


def controlled_path(folder, client, ledger):
    """Two independent HTTP servers, one lab-only client. Disconnect just that client."""
    project = "sm-path-"+uuid4().hex[:12]
    image = "statusmonitor-app:local"
    limits = dict(image=image, read_only=True, cap_drop=["ALL"], mem_limit="64m", cpus=.15,
                  pids_limit=24, networks=["path"], user="65534:65534")
    services = {k: dict(**limits,entrypoint=["python","-m","http.server","8080","--directory","/tmp"])
                for k in ("target","control")}
    services["client"] = dict(**limits,entrypoint=["python","-c","import time; time.sleep(180)"])
    spec = folder/"compose.json"
    spec.write_text(json.dumps(dict(services=services,networks={"path":{"internal":True}})), encoding="ascii")
    overlay = network_overlay(folder,project,"path")
    def compose(*args):
        return run(["docker","compose","-p",project,"-f",str(spec),"-f",overlay,*args],label="path lab",timeout=45)

    # Retain verified numeric addresses so disconnect measures routing, independent of DNS changes.
    resolve = "import socket,json; print(json.dumps([socket.gethostbyname(n) for n in ('control','target')]))"
    probe = """import http.client,json,sys,time
from datetime import datetime, timezone
out=[]
for addr in sys.argv[1:]:
    c=http.client.HTTPConnection(addr,8080,timeout=1)
    start=time.monotonic()
    try:
        c.request('GET','/'); code=c.getresponse().status
    except OSError:
        code=None
    finally:
        c.close()
    out.append([datetime.now(timezone.utc).isoformat(),code,(time.monotonic()-start)*1000])
print(json.dumps(out))
"""
    success = False
    try:
        guard(client)
        compose("up","-d","--no-build","--pull","never")
        cid = compose("ps","-q","client")
        addrs = json.loads(compose("exec","-T","client","python","-c",resolve))
        rows, signals, outcomes = [], [], {}
        for phase in ("baseline","disconnected","recovered"):
            guard(client)
            started = now()
            if phase != "baseline":
                action = "disconnect" if phase == "disconnected" else "connect"
                run(["docker","network",action,project+"_path",cid],label="owned client path",timeout=10)
            control, target = json.loads(compose("exec","-T","client","python","-c",probe,*addrs))
            # Independent check inside the target namespace remains available throughout.
            internal, = json.loads(compose("exec","-T","target","python","-c",probe,"127.0.0.1"))
            expect = None if phase == "disconnected" else 200
            require(control[1] == target[1] == expect and internal[1] == 200, "Path observation mismatch.")
            when, code, ms = target
            rows.append(dict(id=len(rows)+1,checked_at=datetime.fromisoformat(when),is_up=code==200,status_code=code,
                             error_category="connection" if code is None else None,response_time_ms=ms,prediction=None))
            signals.append(signal("control_reachable","isolated-control",datetime.fromisoformat(control[0]),
                                  now(),int(control[1]==200)))
            outcomes[phase] = dict(control=control[1],target=code,inside_target=internal[1])
            ledger.append(dict(phase=phase,start=started.isoformat(),end=now().isoformat()))
        scope = Scope(1,1,datetime.fromisoformat(ledger[-3]["start"]),now())
        result = make_report(scope,rows,signals,"isolated")
        (folder/"path-report.json").write_text(json.dumps(result),encoding="ascii")
        codes = [c["code"] for e in result["correlation"]["timeline"] for c in e["candidates"]]
        require("external_path" in codes,"Same-path control was not correlated.")
        success = True
        return dict(observations=outcomes,candidates=codes)
    finally:
        compose("down" if success else "stop")


def make_report(scope,rows,signals,route):
    data = dict(scope=dict(monitor=scope.monitor,revision=scope.revision,start=scope.start.isoformat(),
                           end=scope.end.isoformat(),snapshot_at=now().isoformat(),timezone="UTC"),
                **summarize(scope,rows,None),anchors=anchors(scope,rows,None,[]),incidents=dict(overlapping=0,first_20=[]))
    return build(data,observation(now()),signals,route=route,capture_status="loaded")


@contextmanager
def local_transfer():
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.settimeout(3)
        listener.bind(("127.0.0.1",0))
        listener.listen(1)
        def receive():
            with listener.accept()[0] as conn:
                conn.settimeout(2)
                total = 0
                while chunk := conn.recv(65536):
                    total += len(chunk)
                return total
        received = pool.submit(receive)
        with socket.create_connection(listener.getsockname(),timeout=2) as sender:
            yield sender
        require(received.result(timeout=3) == 8*1024**2, "Incomplete loopback transfer.")


def main():
    folder = Path(tempfile.mkdtemp(prefix="sm-multisource-"))
    require(not folder.resolve().is_relative_to(Path(__file__).resolve().parents[1]),"Use a private temp directory.")
    require(shutil.disk_usage(folder).free >= 512*1024**2, "Insufficient free space for bounded lab.")
    ledger, rows, checks = [], [], {}
    def save(name, data):
        (folder/name).write_text(json.dumps(data,ensure_ascii=True,allow_nan=False),encoding="ascii")
    phases=("baseline","slow","spike","intermittent","loopback","disk","recovery")
    save("plan.json",dict(phases=phases,path_phases=["baseline","disconnected","recovered"],
                          baseline_samples=5,recovery_samples=5,pause_per_sample_s=1,chunk_bytes=1024**2,chunks=8,
                          disk_limit_bytes=8*1024**2,guard_ms=750,worker_age_limit_s=125,experiment_limit_s=180))
    start = now()
    deadline = time.monotonic()+180
    with httpx.Client(trust_env=False,timeout=2) as client:
        def check_guard():
            require(time.monotonic()<deadline,"Experiment deadline reached.")
            guard(client)
        check_guard()
        try:
            with ThreadPoolExecutor(max_workers=1) as pool, local_experiment(folder/"fixture.jsonl") as (exp,url):
                telemetry = pool.submit(capture,16,2)
                def probe():
                    start_tick = time.perf_counter()
                    status = client.get(url).status_code
                    ms = (time.perf_counter()-start_tick)*1000
                    rows.append(dict(id=len(rows)+1,checked_at=now(),is_up=status==200,status_code=status,
                                     response_time_ms=ms,error_category=None,prediction=None))
                    return status
                block = bytes(1024**2)
                for phase in phases:
                    check_guard()
                    begin = now()
                    exp.switch(phase if phase in {"slow","spike","intermittent"} else "healthy")
                    before = len(rows)
                    if phase in {"baseline","recovery"}:
                        for _ in range(5):
                            check_guard()
                            probe()
                            time.sleep(1)
                    elif phase in {"slow","spike","intermittent"}:
                        for _ in range(3):
                            check_guard()
                            probe()
                    elif phase == "loopback":
                        with local_transfer() as sender:
                            for _ in range(8):
                                check_guard()
                                sender.sendall(block)
                                probe()
                                time.sleep(.5)
                    else:
                        path = folder/"load.bin"
                        try:
                            with path.open("xb") as out:
                                for _ in range(8):
                                    check_guard()
                                    out.write(block)
                                    out.flush()
                                    os.fsync(out.fileno())
                                    probe()
                                    time.sleep(.5)
                            with path.open("rb") as inp:
                                for _ in range(8):
                                    check_guard()
                                    require(len(inp.read(len(block)))==len(block),"Incomplete disk read.")
                        finally:
                            path.unlink(missing_ok=True)
                    ledger.append(dict(phase=phase,start=begin.isoformat(),end=now().isoformat()))
                    checks[phase]=dict(n=len(rows)-before,down=sum(not r["is_up"] for r in rows[before:]),
                                       max_ms=round(max(r["response_time_ms"] for r in rows[before:]),2))
                signals = telemetry.result(timeout=90)
                write_capture(folder/"host.json",signals)
            scope=Scope(1,1,start,now())
            report=make_report(scope,rows,signals,"local")
            save("report.json",report)
            require(checks["baseline"]["down"]==checks["recovery"]["down"]==0 and
                    checks["spike"]["max_ms"]>=500 and checks["intermittent"]["down"]==1,"Fixture mismatch.")
            require(any(s.metric=="cpu" and s.quality=="ok" for s in signals),"CPU observation unavailable.")
            path_result=controlled_path(folder,client,ledger)
            check_guard()
            summary=dict(phases=checks,host_records=len(signals),path=path_result,
                         timeline=report["correlation"]["counts"],private_run=folder.name)
            save("summary.json",summary)
            print(json.dumps(summary))
        finally:
            save("ledger.json",ledger)


if __name__=="__main__":
    main()
