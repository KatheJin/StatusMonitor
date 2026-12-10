"""Collect notices for native code that Python wheel metadata does not enumerate."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
from pathlib import PurePosixPath
import re
import tarfile
import tomllib
from urllib.request import urlopen
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile


# Match the source reviewed alongside the locked Windows wheels.
SOURCE_HASHES = {
    ("cryptography", "51.0.1"): "1f763c5bcb70bd3edcf94ba085ea576de3e1f8ca77703b7c06838a67762d7483",
    ("pydantic-core", "2.46.5"): "10416c15b8839ecc4ef4d0885da76da6fd0f67333a0eb8aff6d93c4b8f2910fc",
    ("rpds-py", "2026.9.1"): "4793ef7f78268b124b73fa933440f01d258bbae01de9fa53e9080c9ab0425a12",
}
OPENSSL_NOTICE_HASH = "7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a"


def read(url, sha256=None):
    with urlopen(url, timeout=60) as response:
        data = response.read(96 * 1024 * 1024 + 1)
    if len(data) > 96 * 1024 * 1024 or (sha256 and hashlib.sha256(data).hexdigest() != sha256):
        raise ValueError("Upstream notice archive failed verification")
    return data


def notices(archive):
    result = {}
    for member in archive:
        path = PurePosixPath(member.name)
        if not member.isfile() or path.is_absolute() or ".." in path.parts:
            continue
        in_license_dir = any(part.lower() in {"licenses", "licences"} for part in path.parts[1:-1])
        if member.size > 1024 * 1024 or not (in_license_dir or re.fullmatch(
                r"(licen[cs]e|copying|copyright|notice|authors|third[-_]party)([.-][\w.-]+)?",
                path.name, re.IGNORECASE)):
            continue
        result["/".join(path.parts[1:])] = archive.extractfile(member).read()
    return result


def repository_notices(archive, prefix, meta):
    # Workspace crates sometimes publish only a license expression. Recover their
    # workspace notices from the exact Git revision recorded by Cargo in the archive.
    revision = json.load(archive.extractfile(prefix + "/.cargo_vcs_info.json"))["git"]["sha1"]
    repository = meta["repository"].removesuffix(".git").rstrip("/")
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", repository)
    if not match or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Review native source repository for " + prefix)
    project = match.group(1)
    tree = json.loads(read(f"https://api.github.com/repos/{project}/git/trees/{revision}"))
    files = {}
    for entry in tree["tree"]:
        name = entry["path"]
        if entry["type"] == "blob" and name.lower().startswith(("license", "copying", "notice", "copyright")):
            files[name] = read(f"https://raw.githubusercontent.com/{project}/{revision}/{quote(name)}")
    return files


def crate_record(item):
    name, version, checksum = item
    url = f"https://static.crates.io/crates/{name}/{name}-{version}.crate"
    with tarfile.open(fileobj=BytesIO(read(url, checksum)), mode="r:gz") as archive:
        prefix = f"{name}-{version}"
        meta = tomllib.loads(archive.extractfile(prefix + "/Cargo.toml").read().decode())["package"]
        files = notices(archive)
        custom = meta.get("license-file")
        if custom and custom not in files:
            path = PurePosixPath(custom)
            if path.is_absolute() or ".." in path.parts or chr(92) in custom:
                raise ValueError("Invalid native notice path in " + prefix)
            files[custom] = archive.extractfile(prefix + "/" + custom).read()
        if not files:
            files = repository_notices(archive, prefix, meta)
        if not files:
            raise ValueError(f"Missing license text in {name} {version}")
    return dict(name=name, version=version, sha256=checksum, source=url,
                license=meta.get("license"), notices=sorted(files)), files


def collect(destination, versions, openssl_versions):
    crates = set()
    sources = []
    with ZipFile(destination, "x", ZIP_DEFLATED) as output:
        for name, version in sorted(versions.items()):
            index = json.loads(read(f"https://pypi.org/pypi/{name}/{version}/json"))
            source, = (file for file in index["urls"] if file["packagetype"] == "sdist")
            checksum = SOURCE_HASHES[(name.lower().replace("_", "-"), version)]
            if source["digests"]["sha256"] != checksum:
                raise ValueError("Native source differs from reviewed version")
            sources.append(dict(name=name, version=version, source=source["url"], sha256=checksum))
            with tarfile.open(fileobj=BytesIO(read(source["url"], checksum)), mode="r:gz") as archive:
                locks = [m for m in archive if PurePosixPath(m.name).name == "Cargo.lock" and m.isfile()]
                if not locks:
                    raise ValueError("Missing native dependency lock for " + name)
                for lock in locks:
                    for entry in tomllib.loads(archive.extractfile(lock).read().decode())["package"]:
                        if entry.get("source", "").startswith("registry+"):
                            crates.add((entry["name"], entry["version"], entry["checksum"]))
                        elif entry.get("source"):
                            raise ValueError("Review non-registry Rust source in " + name)
                for path, data in notices(archive).items():
                    output.writestr(f"{name}-{version}/{path}", data)
        records = []
        with ThreadPoolExecutor(max_workers=6) as pool:
            for record, files in pool.map(crate_record, sorted(crates)):
                records.append(record)
                for path, data in files.items():
                    output.writestr(f"crates/{record['name']}-{record['version']}/{path}", data)
        for version in sorted(set(openssl_versions)):
            if not re.fullmatch(r"[34]\.\d+\.\d+", version):
                raise ValueError("Review OpenSSL version " + version)
            url = f"https://raw.githubusercontent.com/openssl/openssl/openssl-{version}/LICENSE.txt"
            data = read(url, OPENSSL_NOTICE_HASH)
            output.writestr(f"openssl-{version}/LICENSE.txt", data)
            sources.append(dict(name="OpenSSL", version=version, source=url, notice_sha256=hashlib.sha256(data).hexdigest()))
        index = dict(scope="Upstream native source locks, including build, optional and test dependencies. "
                     "This is a conservative notice inventory, not a binary linkage claim.",
                     sources=sources, cargo_packages=records)
        output.writestr("inventory.json", json.dumps(index, indent=2))
    print("Native source digests:", json.dumps(sources))
    print("Native license expressions:", sorted({str(record["license"]) for record in records}))
    print("Native distribution notices:", len(crates), "locked crate versions; OpenSSL", sorted(set(openssl_versions)))
