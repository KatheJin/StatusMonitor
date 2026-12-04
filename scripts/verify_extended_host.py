"""Short ordinary-user Windows acceptance against fresh private archives and this process only."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def aggregates(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        return db.execute("SELECT metric, count(*),sum(json_extract(payload,'$.quality')='ok'),"
                          "max(json_extract(payload,'$.value')) FROM signals GROUP BY metric").fetchall()


def verify(folder, extended):
    label="extended" if extended else "baseline"
    path=folder/(label+".db")
    cmd=[sys.executable,"-m","reporting.host_monitor","--samples","5","--interval","1","--history",str(path)]
    if extended:
        cmd+=["--process-id",str(os.getpid()),"--disk-counters","--network-counters","--boot-events"]
    started=time.monotonic()
    bursts=0
    with subprocess.Popen(cmd,stdout=subprocess.DEVNULL) as proc:
        try:
            while proc.poll() is None:
                if time.monotonic()-started>60:
                    raise RuntimeError("Disposable collector timed out.")
                if path.exists() and bursts<3:
                    try:
                        samples=dict((r[0],r[1]) for r in aggregates(path)).get("cpu",0)
                    except sqlite3.OperationalError:
                        samples=0
                    if samples>bursts:
                        # Same bounded stimulus in both arms. The file is the only I/O target.
                        until=time.perf_counter()+0.12
                        while time.perf_counter()<until:
                            sum(range(200))
                        scratch=folder/"block"
                        scratch.write_bytes(bytes(512*1024))
                        assert len(scratch.read_bytes())==512*1024
                        bursts+=1
                time.sleep(.1)
            if proc.returncode:
                raise RuntimeError("Disposable host collector failed.")
        finally:
            if proc.poll() is None:
                proc.terminate()
    rows=aggregates(path)
    metrics={m:{"valid":n,"rows":count} for m,count,n,_ in rows}
    assert metrics["cpu"]["rows"]==5 and bursts==3
    if extended:
        for key in ("process_cpu","process_read","process_write"):
            assert metrics[key]["valid"]>0
        assert any(v and v>0 for m,_,_,v in rows if m=="process_write")
    return dict(seconds=round(time.monotonic()-started,2),rows=sum(r[1] for r in rows),
                archive_bytes=path.stat().st_size, extensions={k:v for k,v in metrics.items() if
                k.startswith("process_") or k.endswith(("_ops","_queue","_discards","_errors","_total"))})


if __name__=="__main__":
    if sys.platform!="win32":
        raise SystemExit("Windows only.")
    with TemporaryDirectory() as tmp:
        print(json.dumps({k:verify(Path(tmp),k=="extended") for k in ("baseline","extended")},indent=2))
