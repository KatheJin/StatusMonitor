"""Start the loopback dashboard. The default workspace contains only disposable synthetic observations."""
import argparse
import os
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from dashboard.api import create_app
from dashboard.data import Snapshot
from dashboard.demo import populate
from dashboard.service import Workspace

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--diagnostics-dir",type=Path,help="Initialized private approval journal (optional)")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--lab-snapshot",type=Path)
    modes.add_argument("--production-dir",type=Path,help="Private directory published by the approved bridge")
    parser.add_argument("--host-archive",type=Path,help="Frozen host archive for the isolated workspace")
    parser.add_argument("--path-archive",nargs=3,action="append",metavar=("MONITOR","REVISION","FILE"),default=[])
    args = parser.parse_args()
    if args.production_dir and "OPENAI_API_KEY" in os.environ:
        parser.error("Use a credential-free shell for the production dashboard.")
    journal = None
    if args.diagnostics_dir:
        from dashboard.diagnostic_journal import Journal
        if not args.production_dir:
            parser.error("Use a credential-free production dashboard for approval.")
        if args.diagnostics_dir.resolve() == args.production_dir.resolve():
            parser.error("Use separate snapshot and journal directories.")
        journal = Journal(args.diagnostics_dir)
    if not 1024<=args.port<=65535 or not (ROOT/"web/dist/index.html").is_file():
        parser.error("Build web/ first and select an unprivileged port.")
    with ExitStack() as cleanup:
        if args.production_dir:
            from dashboard.live import Live
            if args.host_archive or args.path_archive:
                parser.error("Production mode reads the published snapshot only.")
            workspace = Live(args.production_dir)
        elif args.lab_snapshot:
            snap = Snapshot(args.lab_snapshot)
            if snap.source!="lab" or len(args.path_archive)>2:
                parser.error("Expected an isolated lab workspace with up to two path archives.")
            host = args.host_archive
            paths = {}
            for m,r,file in args.path_archive:
                paths.setdefault((int(m),int(r)),[]).append(Path(file))
            archives = ([host] if host else []) + [p for files in paths.values() for p in files]
            for archive in archives:
                if (archive.resolve().parent != snap.path.parent or not archive.is_file()
                        or archive.stat().st_size > 128 * 1024**2 or Path(str(archive)+"-wal").exists()):
                    parser.error("Use a bounded, checkpointed lab archive beside the frozen snapshot.")
            workspace = Workspace(snap,host,paths)
        else:
            if args.host_archive or args.path_archive:
                parser.error("Demo mode uses only synthetic archives.")
            directory = Path(cleanup.enter_context(TemporaryDirectory(prefix="sm-dashboard-")))
            path,host,paths = populate(directory)
            snap = Snapshot(path)
            workspace = Workspace(snap,host,paths)
        app = create_app(workspace,port=args.port,dist=ROOT/"web/dist",journal=journal)
        uvicorn.run(app,host="127.0.0.1",port=args.port,proxy_headers=False,access_log=False,
                    limit_concurrency=16,timeout_keep_alive=3)


if __name__ == "__main__":
    main()
