"""Offline verification of the four RC assets and the complete portable file manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import ssl
from zipfile import ZipFile


PORTABLE = "StatusMonitor-Portable-x64.zip"
SETUP = "StatusMonitor-Setup-x64.exe"
ASSETS = {PORTABLE, SETUP, "build-source.json", "Third-Party-Notices.zip"}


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
    receipt = json.loads((directory / "build-source.json").read_bytes())
    with ZipFile(directory / PORTABLE) as archive:
        portable_paths = archive.namelist()
        manifest = "StatusMonitor/SHA256SUMS.txt"
        internal = checksums(archive.read(manifest).decode("utf-8"))
        paths_from_manifest = {manifest, *("StatusMonitor/" + p for p in internal)}
        if len(portable_paths) != len(paths_from_manifest) or set(portable_paths) != paths_from_manifest:
            raise ValueError("Portable file inventory differs")
        for path, digest in internal.items():
            if any(part in ("", ".", "..") for part in path.split("/")) or "\\" in path or ":" in path:
                raise ValueError("Invalid portable path")
            with archive.open("StatusMonitor/" + path) as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                    raise ValueError("Portable content differs for " + path)
        trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        trust.load_verify_locations(cadata=archive.read("StatusMonitor/runtime/site/certifi/cacert.pem").decode("ascii"))
        root_names = {value for cert in trust.get_ca_certs() for group in cert["subject"]
                      for key, value in group if key == "commonName"}
        if not root_names or "emSign ECC Root CA - G3" in root_names:
            raise ValueError("Unexpected bundled TLS trust roots")
        product = json.loads(archive.read("StatusMonitor/version.json"))
    if (product["source"] != source or receipt["source"] != source or receipt["portable_build"]["source"] != source
            or product["version"] != receipt["version"] or product["signed"] is not False or receipt["signed"] is not False
            or len(portable_paths) != receipt["portable_build"]["files"]
            or any(receipt["sha256"].get(name) != expected[name] for name in (PORTABLE, SETUP))):
        raise ValueError("Release provenance differs")
    with ZipFile(directory / "Third-Party-Notices.zip") as notices:
        required = {"LICENSE", "THIRD-PARTY-NOTICES.md", "CPython.txt", "WebView2.txt", "frontend.json",
                    "wheel-files.json", "native-components.zip"}
        if not required <= set(notices.namelist()) or notices.testzip() is not None:
            raise ValueError("Incomplete notice archive")
    print(f"Verified {len(expected)} release assets and {len(internal)} portable file hashes at {source}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("distribution", type=Path)
    cli.add_argument("source", help="Audited 40-character merge SHA")
    args = cli.parse_args()
    verify(args.distribution, args.source)
