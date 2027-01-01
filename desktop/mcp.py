"""Packaged stdio entry. No client-supplied directory, grant list or shell."""
import asyncio
import logging
import os
from pathlib import Path
import sqlite3
import sys
from time import sleep


def notice(code):
    # Never forward exception text, SDK logs, incoming frames, paths or grant IDs.
    if sys.stderr:
        print("status-monitor-mcp " + code, file=sys.stderr, flush=True)


def ready(reader):
    # A normal desktop write can temporarily leave a rollback journal.
    # Retry only startup contention. Never ignore a sidecar or cache grants.
    from dashboard.network_share import ReadError, SharedHistory
    for attempt in range(3):
        try:
            ids = reader.grants()
            if ids:
                SharedHistory(reader.file.parent, ids)  # check format, duplicates and cap
            return bool(ids)
        except ReadError as exc:
            if str(exc) != "archive_busy":
                raise
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
        if attempt < 2:
            sleep(0.1)
    raise TimeoutError


def main():
    args = sys.argv[1:]
    if args == ["--assistant"]:
        try:
            from desktop.assistant import run
            return run()
        except Exception:
            notice("registration_or_profile_unavailable")
            return 5
    if args == ["--control"]:
        try:
            from desktop.control_stdio import run
            return run()
        except Exception:
            notice("control_unavailable")
            return 2
    if args == ["--history"]:
        try:
            from desktop.activity import active
            from desktop.features import root
            from desktop.history_read import Archive
            from desktop.history_share import Store
            from desktop.history_stdio import serve_history
            with active():
                home = root()
                store = Store(home/"History"/"network.db", Archive(home/"Monitoring"/"series.db"))
                if not store.list():
                    notice("sharing_disabled")
                    return 2
                return serve_history(store, sys.stdin.buffer, sys.stdout.buffer)
        except Exception:
            notice("history_unavailable")
            return 5
    if args not in ([], ["--check"], ["--diagnose"]):
        notice("invalid_arguments")
        return 2
    verbose = bool(args)
    stage = "runtime"
    try:
        from desktop.activity import active
        from desktop.features import DesktopShare, root
        stage = "profile"
        reader = DesktopShare(root() / "History")
        if verbose:
            try:
                notice("cwd_runtime" if Path.cwd() == Path(sys.executable).parent else "cwd_other")
            except OSError:
                notice("cwd_unavailable")
            notice("env_profile_present" if "LOCALAPPDATA" in os.environ else "env_profile_absent")
        stage = "activity_guard"
        with active():
            if verbose:
                notice("guard_acquired")
            stage = "archive"
            if not ready(reader):
                notice("sharing_disabled")
                return 2
            stage = "sdk"
            from dashboard.network_mcp import serve
            if verbose:
                notice("preflight_ok")
            if args == ["--check"]:
                return 0
            stage = "stdio"
            if not sys.stdin or not sys.stdout:
                raise OSError
            failure = []

            def event(code):
                if code.startswith("frame_"):
                    failure.append(code)
                if verbose or failure:
                    notice(code)

            asyncio.run(serve(reader, event=event))
            return 7 if failure else 0
    except Exception as exc:
        if stage == "archive" and isinstance(exc, TimeoutError):
            notice("archive_busy")
            return 5
        notice(stage + "_unavailable")
        return {"runtime": 3, "profile": 3, "activity_guard": 4, "archive": 5, "sdk": 6, "stdio": 7}[stage]


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    sys.exit(main())
