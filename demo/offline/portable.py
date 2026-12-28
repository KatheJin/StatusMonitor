"""Offline Windows build using only the locked dependencies from a verified portable ZIP."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "desktop"))
import build

SEED = "f39804d854378f5936291f115c6f9d0e5d4b77264cb342f7f4c0948222ecdc2e"
SDK = "5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa"
DLLS = {"Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"}
LOCKS = {
    "requirements-win64.txt": "c3d108861f1e43159540ad5392e762f8dc4adbf00469984d48f5a38d69920fd4",
    "requirements-pywin32.txt": "2de6aed2ead63d2e920e1c40d5b446d041dd21f8d7706f879a5c5f1f249956f9",
}


def offline(seed, output):
    from io import BytesIO
    if os.name != "nt" or sys.version_info[:2] != (3, 14):
        raise SystemExit("Use the verified Windows embedded Python 3.14 runtime.")
    if build.PYTHON != "3.14.11" or build.WEBVIEW != "1.0.3537.50":
        raise ValueError("Runtime or SDK version changed")
    for name, checksum in LOCKS.items():
        lock = (ROOT / "desktop" / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(lock).hexdigest() != checksum:
            raise ValueError("Dependency lock changed")
    raw = seed.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SEED:
        raise ValueError("Unexpected dependency archive")
    with ZipFile(BytesIO(raw)) as archive:
        app = output / "StatusMonitor"
        output.mkdir(exist_ok=False)
        hashes = archive.read("StatusMonitor/SHA256SUMS.txt").decode().splitlines()
        for line in hashes:
            digest, name = line.split("  ", 1)
            if name not in DLLS | {"notices/WebView2.txt"} and not name.startswith("runtime/"):
                continue
            data = archive.read("StatusMonitor/" + name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("Unexpected dependency bytes")
            dest = app / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as handle:
                handle.write(data)
        notices = archive.read("StatusMonitor/notices/native-components.zip")
    build.assemble(output, SDK, native_notices=notices)
    report = output / "build.json"
    result = json.loads(report.read_text(encoding="utf-8"))
    result["offline_dependency_zip_sha256"] = SEED
    report.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    offline(args.seed, args.output.resolve())
