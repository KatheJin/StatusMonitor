"""Bounded Linux/Compose instrumentation for the isolated experiment only."""
import argparse
from datetime import datetime, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import multiprocessing
import os
from pathlib import Path
import signal
import socket
from threading import Lock, Thread
import time

from demo.incidents.fixture import Handler

CONTROL = Path("/tmp/stimulus.json")
STREAM = Path("/tmp/observations.ndjson")
LOCK = Lock()
MODES = {"observer": {"off", "pause", "hold", "cpu"}, "target": {"off", "slow", "503", "timeout", "cpu", "slow_cpu"}}
MAX_AGE = 155


def utc():
    return datetime.now(timezone.utc).isoformat()


def emit(metric, **values):
    line = json.dumps(dict(at=utc(), metric=metric, **values), allow_nan=False)
    with LOCK, STREAM.open("a", encoding="utf-8") as out:
        if out.tell() >= 3_000_000:
            raise RuntimeError("Experiment observation limit")
        out.write(line + "\n")


def mode():
    try:
        config = json.loads(CONTROL.read_bytes())
    except FileNotFoundError:
        return "off"
    return config["mode"] if time.monotonic() < config["until"] else "off"


def set_mode(value, seconds):
    if value not in MODES[os.environ["LAB_ROLE"]] or not 1 <= seconds <= MAX_AGE:
        raise ValueError("Unsupported stimulus or duration")
    tmp = CONTROL.with_suffix(".new")
    tmp.write_text(json.dumps(dict(mode=value, until=time.monotonic()+seconds)))
    tmp.replace(CONTROL)


def burn():
    # A separate process competes in this container's cgroup. Its TTL survives loss of the controller.
    while True:
        if mode() not in {"cpu", "slow_cpu"}:
            time.sleep(.1)
            continue
        end = time.monotonic() + .08
        while time.monotonic() < end:
            sum(range(256))


def cpu_samples():
    path = Path("/sys/fs/cgroup/cpu.stat")
    last = None
    while True:
        emit("telemetry_pulse")
        try:
            usec = int(dict(line.split() for line in path.read_text().splitlines())["usage_usec"])
            now = time.monotonic()
            if last and now > last[0] and usec >= last[1] and now-last[0] <= 3:
                emit("cpu", cores=(usec-last[1])/1e6/(now-last[0]), interval=now-last[0])
            last = now, usec
        except (OSError, KeyError, ValueError):
            last = None
        time.sleep(.5)


def instrument():
    multiprocessing.Process(target=burn, daemon=True).start()
    Thread(target=cpu_samples, daemon=True).start()


def target():
    instrument()
    def serve_request():
        start = time.monotonic()
        state = mode()
        time.sleep({"slow":.7, "slow_cpu":.7, "timeout":5.6}.get(state, 0))
        status = 503 if state == "503" else 200
        emit("app_response", status=status, ms=(time.monotonic()-start)*1000)
        return status
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.status_for_request = serve_request
        server.serve_forever()


def observer():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import Session, sessionmaker
    from threading import Event
    from app.database import engine
    from app.models import CheckResult, Monitor
    from app.worker import run_cycle

    if engine.url.database != "sm_fault_lab" or engine.url.host != "db":
        raise ValueError("Expected disposable lab database")
    command.upgrade(Config("alembic.ini"), "a02_incidents")
    with Session(engine) as session:
        if session.query(Monitor).count():
            raise RuntimeError("Expected new experiment volume")
        address = socket.gethostbyname("target")
        session.add(Monitor(name="fixture", url=f"http://{address}:8080/health"))
        session.commit()

    class LabSession(Session):
        def commit(self):
            result = next((row for row in self.new if isinstance(row, CheckResult)), None)
            if result is None:
                return super().commit()
            started = time.monotonic()
            emit("http_complete", cycle=cycle, status=result.status_code, error=result.error, ms=result.response_time_ms)
            while mode() == "hold":
                time.sleep(.05)
            super().commit()
            emit("committed", cycle=cycle, check=result.id, delay_ms=(time.monotonic()-started)*1000)

    instrument()
    factory = sessionmaker(bind=engine, class_=LabSession, autoflush=False)
    stop = Event()
    cycle = 0
    while True:
        started = time.monotonic()
        if mode() != "pause":
            cycle += 1
            emit("cycle", cycle=cycle)
            run_cycle(stop, session_factory=factory)
        time.sleep(max(.03, 1-(time.monotonic()-started)))


def witness():
    import psycopg
    # Independent write transaction and read of committed CheckResults.
    with psycopg.connect(host="db", dbname="sm_fault_lab", user="lab", password=os.environ["POSTGRES_PASSWORD"],
                         connect_timeout=3, autocommit=True) as db:
        db.execute("CREATE TABLE lab_pulse(t timestamptz not null)")
        while True:
            start = time.monotonic()
            db.execute("INSERT INTO lab_pulse VALUES (clock_timestamp())")
            if db.execute("SELECT to_regclass('public.check_results')").fetchone()[0]:
                last, = db.execute("SELECT max(id) FROM check_results").fetchone()
                emit("writer_pulse", visible=last)
            conn = HTTPConnection("target", 8080, timeout=1.5)
            try:
                conn.request("GET", "/health")
                status = conn.getresponse().status
            except (OSError, TimeoutError):
                status = None
            finally:
                conn.close()
            emit("direct", status=status)
            time.sleep(max(.1, 1-(time.monotonic()-start)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["serve","set","dump"])
    parser.add_argument("value", nargs="?")
    parser.add_argument("seconds", nargs="?", type=int)
    args = parser.parse_args()
    if args.command == "serve":
        signal.alarm(15 * 60)  # Stop collection if the external controller is lost.
        {"target":target, "observer":observer, "witness":witness}[os.environ["LAB_ROLE"]]()
    elif args.command == "set":
        set_mode(args.value, args.seconds)
        print(utc())
    elif args.command == "dump":
        if STREAM.stat().st_size > 3_001_000:
            raise RuntimeError("Experiment too large")
        print(STREAM.read_text(), end="")
