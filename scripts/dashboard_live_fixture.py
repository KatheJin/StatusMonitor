"""Synthetic production-mode browser fixture in a private, test-owned temporary directory."""
import argparse
import os
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile

from dashboard.data import create
from dashboard.live import PERIOD, WINDOW, copy_host, mark, refresh
from reporting.host_history import append, open_writer, stamp
from reporting.signals import signal


def create_fixture(path, end, *, overlap=False):
    with tempfile.TemporaryDirectory() as tmp:
        host = Path(tmp)/"host.db"
        with closing(open_writer(host)) as db:
            for minutes,cpu in ((15,35),(6,92),(5,40)):
                at=end-timedelta(minutes=minutes,seconds=4)
                samples = [signal("cpu","host",at,at,cpu), signal("write_latency","disk-total",at,at,28,5)]
                if overlap:
                    samples += [signal("rx","nic-123456abcdef",at,at,12000000,5),
                                signal("rx_capacity","nic-123456abcdef",at,at,100000000,5)]
                append(db,samples,at,5)
        with closing(create(path,"production",end-WINDOW,end)) as db:
            db.execute("INSERT INTO monitors VALUES(9,'Monitor 9',1,1)")
            db.execute("INSERT INTO scopes VALUES(9,1,1,NULL)")
            for i,minutes in enumerate((15,14,6,5,4),1):
                status=503 if i==4 else 200
                db.execute("INSERT INTO checks VALUES (?,9,1,?,?,?,?,?,?,?,?)",
                           (i,stamp(end-timedelta(minutes=minutes)),int(status==200),status,
                            650 if i==3 else 35,None,("anomaly" if i==3 else "normal") if i<5 else None,
                            (2 if i==3 else .5) if i<5 else None,1 if i<5 else None))
            db.execute("INSERT INTO incidents VALUES(1,9,1,?,NULL)",(stamp(end-timedelta(minutes=5)),))
            copy_host(host,db,end-WINDOW,end)
            db.commit()


def mock_responses(handler=None):
    import json
    import httpx
    from reporting.rag import example_answer

    def respond(request):
        body = json.loads(request.content)
        wire = json.loads(body["input"])
        answer = handler(request,wire) if handler else example_answer(wire["choices"])
        if isinstance(answer,httpx.Response):
            return answer
        return httpx.Response(200,json={"model":body["model"],"status":"completed","service_tier":"default",
            "usage":{"input_tokens":100,"output_tokens":10,"input_tokens_details":{"cached_tokens":0}},
            "output":[{"type":"message","role":"assistant","status":"completed",
                       "content":[{"type":"output_text","text":json.dumps(answer)}]}]})
    return httpx.MockTransport(respond)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("action",choices=("old","fresh","failure","serve","serve-ai","mock-once"))
    p.add_argument("--ticket")
    args=p.parse_args()
    root=args.root.resolve(strict=True)
    if root.parent != Path(tempfile.gettempdir()).resolve() or not root.name.startswith("sm-dashboard-browser-"):
        p.error("Expected the disposable browser test directory.")
    if args.action=="mock-once":
        import asyncio
        from dashboard.diagnostic_journal import Journal
        from dashboard.diagnostic_evidence import MODEL
        from dashboard.invoker import invoke
        from dashboard.live import Live
        status = asyncio.run(invoke(Live(root), Journal(root/"journal"), args.ticket, MODEL,
                                    transport=mock_responses(), wait_seconds=15))
        if status!="simulated":
            raise RuntimeError(status)
        raise SystemExit(0)
    elif args.action in {"serve","serve-ai"}:
        import threading
        import time
        import uvicorn
        from dashboard.api import create_app
        from dashboard.live import Live
        journal = None
        port = 18766
        if args.action=="serve-ai":
            from dashboard.diagnostic_journal import Journal
            journal = Journal(root/"journal",create=True)
            now = datetime.now(timezone.utc)-timedelta(seconds=PERIOD+1)
            refresh(root,lambda path:create_fixture(path,now,overlap=True),now=now)
            port = 18767
        assets = "dist-network" if os.environ.get("DASHBOARD_TEST_DEV_ASSETS") == "1" else "dist"
        app=create_app(Live(root),port=port,dist=Path(__file__).resolve().parents[1]/"web"/assets,journal=journal)
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,access_log=False,proxy_headers=False))
        def stop():
            while not (root/"stop").exists():
                time.sleep(.2)
            server.should_exit=True
        threading.Thread(target=stop,daemon=True).start()
        server.run()
        raise SystemExit()
    now=datetime.now(timezone.utc)
    if args.action=="failure":
        mark(root,"failed",now)
    else:
        # Exercise a snapshot boundary that a JavaScript Date cannot represent exactly.
        end=(now-timedelta(minutes=20)).replace(microsecond=123456) if args.action=="old" else now
        result=refresh(root,lambda output:create_fixture(output,end),now=end)
        if result!="published":
            raise RuntimeError("Expected a new synthetic generation.")
