"""Build the x64 desktop distribution in a new output directory on Windows. No installation or publishing."""
import argparse
import brand
from native_notices import collect
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "3.14.11"
PYTHON_HASH = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
WEBVIEW = "1.0.3537.50"
MODULES = {
    "app": "http_status",
    "dashboard": "api data diagnostic_journal network_reference network_runs network_product network_key network_sender network_share network_mcp",
    "desktop": ("engine features sender mcp activity recovery comparison node_transport monitor counters "
                "timeline series_report quality quality_schedule quality_stats quality_store history_read "
                "history_compare history_share history_stdio quality_export quality_diagnosis "
                "control control_pipe control_link control_stdio diagnosis diagnosis_read "
                "assistant assistant_config assistant_jobs assistant_host assistant_turn assistant_background"),
    "reporting": ("active_network connection_environment correlation evidence evidence_query grounded host host_history host_monitor "
                  "investigation knowledge local_network locales narrative network_advice network_assessment network_checks "
                  "network_fixture network_path network_plan network_report network_resolver windows_resolver windows_network openai_provider paired_preflight path_history provider "
                  "observer_gateway proxy_fixture proxy_paths rag remote_contract remote_observer retrieval signals windows_script"),
    "reporting/agent": "types tools runner check local",
}
SCRIPTS = ("network-route.ps1", "path-adapter.ps1", "windows-samples.ps1")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(url, target):
    with urlopen(url, timeout=90) as source, target.open("xb") as dest:
        shutil.copyfileobj(source, dest)


def build(output):
    if os.name != "nt" or sys.version_info[:2] != (3, 14):
        raise SystemExit("Build on Windows x64 with CPython 3.14")
    output.mkdir(parents=True, exist_ok=False)
    app = output / "StatusMonitor"
    runtime = app / "runtime"
    runtime.mkdir(parents=True)
    notices = app / "notices"
    notices.mkdir()
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp)
        embed = scratch / "python.zip"
        fetch(f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip", embed)
        if digest(embed) != PYTHON_HASH:
            raise ValueError("Python archive checksum mismatch")
        with ZipFile(embed) as archive:
            archive.extractall(runtime)
        (runtime / "python314._pth").write_text("python314.zip\n.\nsite\n../application\n", encoding="ascii")
        # Install wheels at build time. The embedded runtime never invokes pip or user site packages.
        subprocess.run([sys.executable, "-m", "pip", "install", "--require-hashes", "--only-binary=:all:", "--no-deps", "--no-compile",
                        "--target", scratch / "wheel-site", "-r", ROOT / "desktop/requirements-win64.txt"], check=True)
        # pip generates development CLI launchers in bin. The desktop only imports modules.
        def runtime_files(directory, names):
            if Path(directory) == scratch / "wheel-site":
                return {"bin", "Scripts", "__pycache__"}
            if any(part.endswith(".dist-info") for part in Path(directory).parts):
                return set()
            return {n for n in names if n in {"test", "tests", "__pycache__"} or
                    n.endswith("_test.py") or (n.startswith("test_") and n.endswith(".py"))}
        shutil.copytree(scratch / "wheel-site", runtime / "site", ignore=runtime_files)
        # The pinned SDK uses these Windows bindings for stdio and child ownership.
        # Stage the needed files without registering COM or executing pywin32's .pth hooks.
        subprocess.run([sys.executable, "-m", "pip", "install", "--require-hashes", "--only-binary=:all:", "--no-deps", "--no-compile",
                        "--target", scratch/"win-bindings", "-r", ROOT / "desktop/requirements-pywin32.txt"], check=True)
        bindings = scratch/"win-bindings"
        for name in ("win32api.pyd","win32job.pyd","_win32sysloader.pyd","pywintypes314.dll","pywintypes.py","win32con.py"):
            matches = list(bindings.rglob(name))
            if len(matches) != 1:
                raise ValueError("Missing or ambiguous Windows stdio dependency: " + name)
            shutil.copyfile(matches[0], runtime/name)
        dist_info = next(bindings.glob("pywin32-*.dist-info"))
        shutil.copytree(dist_info, runtime/"site"/dist_info.name)
        sdk = scratch / "webview.nupkg"
        fetch(f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{WEBVIEW}/microsoft.web.webview2.{WEBVIEW}.nupkg", sdk)
        sdk_hash = digest(sdk)
        if sdk_hash != "5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa":
            raise ValueError("WebView2 SDK archive checksum mismatch")
        with ZipFile(sdk) as archive:
            for filename in ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"):
                (app / filename).write_bytes(archive.read("lib/net462/" + filename))
            (app / "WebView2Loader.dll").write_bytes(archive.read("runtimes/win-x64/native/WebView2Loader.dll"))
            license_name = next(n for n in archive.namelist() if n.lower() == "license.txt")
            (notices / "WebView2.txt").write_bytes(archive.read(license_name))
    assemble(output, sdk_hash)


def assemble(output, sdk_hash, *, native_notices=None):
    """Assemble current sources with an already verified Windows runtime and SDK."""
    app = output / "StatusMonitor"
    runtime, notices = app / "runtime", app / "notices"
    source = app / "application"
    for package, names in MODULES.items():
        folder = source / package
        folder.mkdir(parents=True)
        for name in names.split():
            shutil.copyfile(ROOT / package / (name + ".py"), folder / (name + ".py"))
    (source / "scripts").mkdir()
    for name in SCRIPTS:
        shutil.copyfile(ROOT / "scripts" / name, source / "scripts" / name)
    for group in ("", "network"):
        original = ROOT / "knowledge" / group
        target = source / "knowledge" / group
        target.mkdir(parents=True, exist_ok=True)
        for file in [original / "manifest.json", *original.glob("K-*.v1.json")]:
            shutil.copyfile(file, target / file.name)
    ui = source / "ui"
    # A public/ file, stale asset or local report must never ride along with the compiled UI.
    dist = ROOT / "web/dist-desktop"
    files = [f.relative_to(dist).as_posix() for f in dist.rglob("*") if f.is_file()]
    if (len(files) != 3 or "desktop.html" not in files or
            not all(any(re.fullmatch(r"assets/desktop-[A-Za-z0-9_-]+\." + ext, f) for f in files)
                    for ext in ("css", "js"))):
        raise ValueError("Review unexpected desktop frontend inventory")
    shutil.copytree(dist, ui)
    (ui / "desktop.html").rename(ui / "index.html")
    brand.write(app, ui)
    for package in ("react", "react-dom", "scheduler", "lucide-react"):
        pkg = ROOT / "web/node_modules" / package
        license_file = next(p for p in pkg.iterdir() if p.name.lower() in ("license", "license.md", "license.txt"))
        shutil.copyfile(license_file, notices / (package + ".txt"))
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
        shutil.copyfile(ROOT / name, app / name)
    shutil.copyfile(ROOT / "docs/windows-desktop.md", app / "README.md")
    version = (ROOT / "desktop/VERSION").read_text(encoding="ascii").strip()
    source_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    (app / "version.json").write_text(json.dumps({"product": "Status Monitor Desktop", "version": version,
                                                "source": source_commit, "signed": False}, indent=2), encoding="ascii")
    inventory = sorted((d.metadata["Name"], d.version, d.metadata.get("License-Expression") or d.metadata.get("License"))
                       for d in metadata.distributions(path=[runtime / "site"]))
    (notices / "dependencies.json").write_text(json.dumps(inventory, ensure_ascii=True, indent=2), encoding="utf-8")
    native_versions = {name: version for name, version, _ in inventory
                       if name.lower().replace("_", "-") in {"cryptography", "pydantic-core", "rpds-py"}}
    if len(native_versions) != 3:
        raise ValueError("Review native wheel inventory")
    ssl_info = subprocess.check_output([runtime / "python.exe", "-I", "-B", "-c",
        "import ssl; from cryptography.hazmat.backends.openssl.backend import backend; "
        "print(ssl.OPENSSL_VERSION.split()[1], backend.openssl_version_text().split()[1])"], text=True)
    if native_notices is None:
        collect(notices / "native-components.zip", native_versions, ssl_info.split())
    else:
        (notices / "native-components.zip").write_bytes(native_notices)
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid Windows version")
    attributes = output / "DesktopVersion.cs"
    attributes.write_text(f'[assembly:System.Reflection.AssemblyVersion("{version}.0")]\n'
                          f'[assembly:System.Reflection.AssemblyFileVersion("{version}.0")]\n', encoding="ascii")
    subprocess.run([csc, "/nologo", "/codepage:65001", "/platform:x64", "/target:winexe", "/optimize+",
                    "/out:" + str(app / "StatusMonitor.exe"), "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
                    "/r:System.Security.dll", "/win32icon:" + str(app/"StatusMonitor.ico"),
                    "/win32manifest:" + str(ROOT/"desktop/app.manifest"),
                    "/r:System.Web.Extensions.dll", "/r:" + str(app / "Microsoft.Web.WebView2.Core.dll"),
                    "/r:" + str(app / "Microsoft.Web.WebView2.WinForms.dll"),
                    "/resource:" + str(ROOT/"desktop/theme.json") + ",desktop-theme.json", attributes, ROOT / "desktop/Theme.cs", ROOT / "desktop/Window.cs", ROOT / "desktop/Background.cs", ROOT / "desktop/Chrome.cs", ROOT / "desktop/Controls.cs", ROOT / "desktop/Job.cs", ROOT / "desktop/installer/Guard.cs", "/r:System.Management.dll"], check=True)
    subprocess.run([runtime / "python.exe", "-I", "-B", "-c",
                    "from dashboard.network_mcp import serve; from desktop.engine import application; from reporting.retrieval import Index; assert Index.load().sections"],
                   cwd=output, check=True)
    files = sorted(p for p in app.rglob("*") if p.is_file())
    for f in files:
        # Public CA roots shipped by the pinned certifi wheel are required by httpx.
        if f == runtime / "site/certifi/cacert.pem" and digest(f) == "bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1":
            continue
        if (f.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".pfx", ".p12", ".dpapi",
                                ".pcap", ".pcapng", ".smbackup", ".map"} or f.name.startswith(".env")
                or set(f.relative_to(app).parts) & {".git", "test", "tests", "experiments", "demo", "__pycache__"}):
            raise ValueError("Unexpected private material")
    manifest = "".join(digest(f) + "  " + f.relative_to(app).as_posix() + "\n" for f in files)
    (app / "SHA256SUMS.txt").write_text(manifest, encoding="utf-8")
    zipfile = output / "StatusMonitor-win-x64.zip"
    with ZipFile(zipfile, "x", ZIP_DEFLATED, compresslevel=6) as archive:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                archive.write(f, f.relative_to(output))
    report = dict(source=source_commit, version=version,
                  python=PYTHON, python_zip_sha256=PYTHON_HASH, webview_sdk=WEBVIEW, webview_nupkg_sha256=sdk_hash,
                  files=len(files)+1, unpacked_bytes=sum(f.stat().st_size for f in app.rglob("*") if f.is_file()),
                  zip_bytes=zipfile.stat().st_size, sha256=digest(zipfile))
    (output / "build.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (output / "SHA256SUMS.txt").write_text(report["sha256"] + "  " + zipfile.name + "\n", encoding="ascii")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output.resolve())
