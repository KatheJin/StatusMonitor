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
    parser.add_argument("--network-mode", choices=("lab", "gateway", "internet-once", "path-once", "vpn-once"), help="Enable active diagnostics only in a separate development instance.")
    parser.add_argument("--vpn-interface-index", type=int, help="Expected active Windows tunnel interface for vpn-once")
    parser.add_argument("--network-proxy", action="append", default=[], help="Approved local http:// or socks5h://127.0.0.1:PORT, without credentials")
    parser.add_argument("--allow-system-path", action="store_true", help="Explicitly allow a proxy-free path through OS routing in path-once mode")
    parser.add_argument("--network-state", type=Path, help="Private local directory for active run history")
    parser.add_argument("--network-pilot-dir", type=Path, help="Offline import of the retained EC2 pilot")
    parser.add_argument("--network-study", type=Path, help="Verified ticket/receipt bundle from the isolated lab")
    parser.add_argument("--network-pair", type=Path, nargs=2, metavar=("TRIAL", "POLICY"),
                        help="Privately retained selected ticket and its operator-approved policy")
    parser.add_argument("--dev-assets", action="store_true", help="Use the separate development build for demo browser tests")
    parser.add_argument("--diagnostics-dir",type=Path,help="Initialized private approval journal (optional)")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--lab-snapshot",type=Path)
    modes.add_argument("--production-dir",type=Path,help="Private directory published by the approved bridge")
    parser.add_argument("--host-archive",type=Path,help="Frozen host archive for the isolated workspace")
    parser.add_argument("--path-archive",nargs=3,action="append",metavar=("MONITOR","REVISION","FILE"),default=[])
    args = parser.parse_args()
    if args.vpn_interface_index is not None or args.network_mode == "vpn-once":
        from reporting.active_network import check_vpn_profile
        try:
            check_vpn_profile(args.network_mode, args.vpn_interface_index)
        except ValueError as exc:
            parser.error(str(exc))
    if args.network_proxy or args.allow_system_path or args.network_mode == "path-once":
        from reporting.proxy_paths import Policy
        try:
            Policy(args.network_mode, tuple(args.network_proxy), args.allow_system_path)
        except ValueError as exc:
            parser.error(str(exc))
    if args.dev_assets and args.production_dir:
        parser.error("Development assets require a separate development workspace.")
    dist = ROOT / "web" / ("dist-network" if args.network_mode or args.dev_assets else "dist")
    if args.network_mode and (args.production_dir or args.lab_snapshot or args.diagnostics_dir or
                              args.host_archive or args.path_archive or args.port in {8765, 8766, 8767}):
        parser.error("Use a dedicated development port and workspace for active diagnostics.")
    if (args.network_state or args.network_pilot_dir or args.network_study or args.network_pair) and not args.network_mode:
        parser.error("Network history and reference files require an explicit network mode.")
    if (args.production_dir or args.network_mode) and "OPENAI_API_KEY" in os.environ:
        parser.error("Use a credential-free shell for the production dashboard.")
    journal = None
    if args.diagnostics_dir:
        from dashboard.diagnostic_journal import Journal
        if not args.production_dir:
            parser.error("Use a credential-free production dashboard for approval.")
        if args.diagnostics_dir.resolve() == args.production_dir.resolve():
            parser.error("Use separate snapshot and journal directories.")
        journal = Journal(args.diagnostics_dir)
    if not 1024<=args.port<=65535 or not (dist/"index.html").is_file():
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
        network = None
        network_product = None
        references = None
        if args.network_mode:
            from dashboard.network_runs import sessions
            from dashboard.network_reference import load_references
            parent = Path(os.environ.get("LOCALAPPDATA") or Path.home())
            directory = args.network_state or parent / "StatusMonitor-network-diagnostics"
            if os.name == "nt" and args.port == 8770:
                from dashboard.network_product import Product, directories
                try:
                    if directory.resolve() == directories()[2]:
                        network_product = Product.local()
                except (ValueError, OSError, KeyError):
                    print("Product AI unavailable. Local network diagnostics are available.")
            network = cleanup.enter_context(sessions(directory, args.network_mode, endpoints=args.network_proxy,
                                                    allow_system=args.allow_system_path, vpn_index=args.vpn_interface_index))
            references = load_references(args.network_pilot_dir, args.network_study, args.network_pair)
        app = create_app(workspace, port=args.port, dist=dist, journal=journal, network=network,
                         network_references=references, network_product=network_product)
        uvicorn.run(app,host="127.0.0.1",port=args.port,proxy_headers=False,access_log=False,
                    limit_concurrency=16,timeout_keep_alive=3)


if __name__ == "__main__":
    main()
