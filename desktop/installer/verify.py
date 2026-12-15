"""Offline verification of the four RC assets and the complete portable file manifest."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import ssl
from zipfile import ZipFile


PORTABLE = "StatusMonitor-Portable-x64.zip"
SETUP = "StatusMonitor-Setup-x64.exe"
ASSETS = {PORTABLE, SETUP, "build-source.json", "Third-Party-Notices.zip"}


# Inspect release bytes only. Never include the matched value or a private path in errors.
PRIVATE = re.compile(
    rb"(?<![A-Za-z0-9])(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}|(?:AKIA|ASIA)[A-Z0-9]{16}"
    rb"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"
    rb"|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----\s+[A-Za-z0-9+/]{32,}"
    rb"|[a-zA-Z]:[\\/]+[Uu]sers[\\/]+[\w.-]+[\\/]+"
    rb"|(?:https?|postgres(?:ql)?)://[^\s/@:]{1,128}:[^\s/@]{1,160}@"
)
EXCLUDED = {".db", ".db3", ".sqlite", ".sqlite3", ".dpapi", ".smbackup", ".bak", ".log", ".jsonl",
            ".pcap", ".pcapng", ".dmp", ".pfx", ".p12", ".key", ".pkl", ".parquet", ".onnx", ".map"}
EXCLUDED_DIRS = {".git", ".aws", "credentials", "experiments", "research", "demo", "backups", "receipts"}


# See the archive review in docs/beta-checklist.md. Three Rust extensions embed the
# hosted builder's profile prefix. Three Python modules have example URLs in docs.
# Bind each finding to the exact member and bytes from a hash-locked upstream wheel.
REVIEWED_WHEEL_FILES = {
    "runtime/site/cryptography/hazmat/bindings/_rust.pyd":
        "2ae1a27cbab160132751b03aea62b83a397ba1c050e17e786204c1061dc3468b",
    "runtime/site/httpx/_urls.py":
        "757f7d551d4348e1e9828f40abb3f360ee0529dc6a2a3c32369f20adff1d1cdd",
    "runtime/site/httpx2/_urls.py":
        "7ffaa9f3df526162d11e35f551358b32053e0de4df8080b95e7aba48eaa98540",
    "runtime/site/pydantic/networks.py":
        "80207dea0b741bbb625438559c97e92abd4044be6a907f923d992e364986d8ee",
    "runtime/site/pydantic_core/_pydantic_core.cp314-win_amd64.pyd":
        "4aed666af55612c3836f1d8ccb632fd6c2e70bee29a59eb191e2c02561eda1bc",
    "runtime/site/rpds/rpds.cp314-win_amd64.pyd":
        "3b81cb670522b77a53ce3c4258b438605ffbbf65720cf74926f2a5f5356c8a45",
}


def sensitive(data):
    # Avoid a full regex pass over binaries that contain none of the possible markers.
    markers = (b"sk-", b"AKIA", b"ASIA", b"ghp_", b"gho_", b"ghu_", b"ghs_", b"ghr_", b"github_pat_",
               b"-----BEGIN", b"Users", b"users", b"://")
    return any(marker in data for marker in markers) and PRIVATE.search(data)


def inspect_payload(path, data, depth=0):
    parts = path.lower().split("/")
    if (any(p in ("", ".", "..") or p.startswith(".env") for p in parts) or "\\" in path or ":" in path
            or EXCLUDED_DIRS.intersection(parts) or Path(parts[-1]).suffix in EXCLUDED
            or parts[-1].endswith(("-wal", "-shm", "-journal")) or data.startswith(b"SQLite format 3\x00")):
        raise ValueError("Forbidden distribution entry")
    if (path.startswith("application/") and path.endswith((".py", ".js", ".json", ".html", ".ps1"))
            and re.search(rb"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", data)):
        raise ValueError("Review contact information in application payload")
    expected = REVIEWED_WHEEL_FILES.get(path) if depth == 0 else None
    if expected is not None:
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Recheck changed third-party example or build path")
    elif sensitive(data) or (b"\x00" in data and sensitive(data.replace(b"\x00", b""))):
        raise ValueError("Possible secret or user profile in distribution " + hashlib.sha256(data).hexdigest()[:12])
    if path.lower().endswith(".zip") or data.startswith(b"PK\x03\x04"):
        if depth >= 1:
            raise ValueError("Unexpected nested archive")
        with ZipFile(BytesIO(data)) as nested:
            unique_files(nested)
            for member in nested.infolist():
                if not member.is_dir():
                    inspect_payload(member.filename, nested.read(member), depth + 1)


def unique_files(archive):
    names = [name.casefold() for name in archive.namelist()]
    if len(names) != len(set(names)):
        raise ValueError("Ambiguous archive paths")


def verify_notices(directory, portable):
    with ZipFile(directory / "Third-Party-Notices.zip") as notices:
        unique_files(notices)
        names = set(notices.namelist())
        required = {"LICENSE", "THIRD-PARTY-NOTICES.md", "CPython.txt", "WebView2.txt", "frontend.json",
                    "wheel-files.json", "native-components.zip", "dependencies.json"}
        if not required <= names:
            raise ValueError("Incomplete notice archive")
        frontend = json.loads(notices.read("frontend.json"))
        if {pkg["name"] for pkg in frontend} != {"react", "react-dom", "scheduler", "lucide-react"}:
            raise ValueError("Frontend notice inventory differs")
        wheels = json.loads(notices.read("wheel-files.json"))
        installed = {p.split("/")[3] for p in portable.namelist()
                     if p.startswith("StatusMonitor/runtime/site/") and p.endswith(".dist-info/METADATA")}
        if not installed or {w["distribution"] for w in wheels} != installed:
            raise ValueError("Wheel notice inventory differs")
        copies = {"CPython.txt": "runtime/LICENSE.txt", "LICENSE": "LICENSE",
                  "THIRD-PARTY-NOTICES.md": "THIRD-PARTY-NOTICES.md"}
        for wheel in wheels:
            if not wheel["files"]:
                raise ValueError("Missing wheel license")
            for src in wheel["files"]:
                copies[src.removeprefix("runtime/site/")] = src
        for name in ("WebView2.txt", "dependencies.json", "native-components.zip",
                     *(pkg["notice"] for pkg in frontend)):
            copies[name] = "notices/" + name
        if names != set(copies) | {"frontend.json", "wheel-files.json"}:
            raise ValueError("Unexpected notice contents")
        for name in names:
            data = notices.read(name)
            inspect_payload(name, data)
            if name in copies and data != portable.read("StatusMonitor/" + copies[name]):
                raise ValueError("Bundled notice differs")
        # The Actions archive may also carry an unpacked copy for inspection.
        folder = directory / "notices"
        if folder.exists():
            files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
            if files != names or any((folder / p).read_bytes() != notices.read(p) for p in files):
                raise ValueError("Unpacked notices differ")
        print(f"Checked {len(wheels)} wheel and {len(frontend)} frontend notice sets against shipped files")


def checksums(text):
    result = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match or match[2] in result:
            raise ValueError("Invalid checksum manifest")
        result[match[2]] = match[1]
    return result


def verify(directory, source):
    expected = checksums((directory / "SHA256SUMS.txt").read_text(encoding="ascii"))
    if set(expected) != ASSETS or not re.fullmatch("[0-9a-f]{40}", source):
        raise ValueError("Unexpected release files or source revision")
    for name, digest in expected.items():
        with (directory / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise ValueError("Release checksum mismatch for " + name)
    if {p.name for p in directory.iterdir()} - ASSETS - {"SHA256SUMS.txt", "notices"}:
        raise ValueError("Unexpected file beside release assets")
    for name in (SETUP, "build-source.json", "SHA256SUMS.txt"):
        inspect_payload(name, (directory / name).read_bytes())
    receipt = json.loads((directory / "build-source.json").read_bytes())
    with ZipFile(directory / PORTABLE) as archive:
        unique_files(archive)
        portable_paths = archive.namelist()
        manifest = "StatusMonitor/SHA256SUMS.txt"
        internal = checksums(archive.read(manifest).decode("utf-8"))
        paths_from_manifest = {manifest, *("StatusMonitor/" + p for p in internal)}
        if len(portable_paths) != len(paths_from_manifest) or set(portable_paths) != paths_from_manifest:
            raise ValueError("Portable file inventory differs")
        for path, digest in internal.items():
            if any(part in ("", ".", "..") for part in path.split("/")) or "\\" in path or ":" in path:
                raise ValueError("Invalid portable path")
            data = archive.read("StatusMonitor/" + path)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("Portable content differs")
            inspect_payload(path, data)
        inspect_payload(manifest, archive.read(manifest))
        verify_notices(directory, archive)
        trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        trust.load_verify_locations(cadata=archive.read("StatusMonitor/runtime/site/certifi/cacert.pem").decode("ascii"))
        root_names = {value for cert in trust.get_ca_certs() for group in cert["subject"]
                      for key, value in group if key == "commonName"}
        if not root_names or "emSign ECC Root CA - G3" in root_names:
            raise ValueError("Unexpected bundled TLS trust roots")
        product = json.loads(archive.read("StatusMonitor/version.json"))
    if (product["source"] != source or receipt["source"] != source or receipt["portable_build"]["source"] != source
            or product["version"] != (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
            or receipt["portable_build"]["sha256"] != expected[PORTABLE]
            or receipt["portable_build"]["version"] != receipt["version"]
            or product["version"] != receipt["version"] or product["signed"] is not False or receipt["signed"] is not False
            or len(portable_paths) != receipt["portable_build"]["files"]
            or any(receipt["sha256"].get(name) != expected[name] for name in (PORTABLE, SETUP))):
        raise ValueError("Release provenance differs")
    # Compare these verified raw bytes with each archive:false artifact digest.
    for name in sorted(ASSETS | {"SHA256SUMS.txt"}):
        print("VERIFIED_FILE", hashlib.sha256((directory / name).read_bytes()).hexdigest(), name)
    print("Distribution privacy checks passed for Setup, portable files, metadata and nested archives")
    print(f"Verified {len(expected)} release assets and {len(internal)} portable file hashes at {source}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("distribution", type=Path)
    cli.add_argument("source", help="Audited 40-character merge SHA")
    args = cli.parse_args()
    verify(args.distribution, args.source)
