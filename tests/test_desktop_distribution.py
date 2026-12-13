"""Synthetic release blockers. Never use a real key, profile, report or database."""
from io import BytesIO
from zipfile import ZipFile

import pytest

from desktop.installer.verify import inspect_payload


@pytest.mark.parametrize(("name", "payload"), [
    ("application/history.sqlite3", b""),
    ("runtime/series.db-wal", b""),
    ("application/cache.bin", b"SQLite format 3\x00"),
    ("application/ui/.env.local", b""),
    ("application/research/sample.csv", b""),
    ("notices/demo/observation.json", b""),
    ("application/export.smbackup", b""),
    ("application/ui/intro.js", b"demo@example.invalid"),
    ("application/config.json", b"sk-" + b"X" * 38),
    ("runtime/secret", b"-----BEGIN PRIVATE KEY-----\n" + b"X" * 64),
    ("product.exe", ("C:" + "/Users/Example/profile").encode("utf-16le")),
    ("data.txt", b"https://demo:placeholder@example.invalid/"),
])
def test_reject_private_payload_without_disclosing_values(name, payload):
    with pytest.raises(ValueError) as rejected:
        inspect_payload(name, payload)
    assert name not in str(rejected.value)
    assert "Example" not in str(rejected.value)
    assert "placeholder" not in str(rejected.value)


def test_nested_archive_is_inspected():
    data = BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr("copy.db", b"")
    with pytest.raises(ValueError):
        inspect_payload("notices/native-components.zip", data.getvalue())
    inspect_payload("notices/LICENSE", b"Copyright <author@example.invalid>")
    inspect_payload("runtime/site/certifi/cacert.pem", b"-----BEGIN CERTIFICATE-----")


def test_reviewed_wheel_findings_bind_both_path_and_full_digest(monkeypatch):
    from hashlib import sha256
    from desktop.installer.verify import REVIEWED_WHEEL_FILES

    example = b"https://demo:placeholder@example.invalid/"
    name = "runtime/site/httpx/_urls.py"
    assert len(REVIEWED_WHEEL_FILES) == 6
    with pytest.raises(ValueError, match="changed third-party"):
        inspect_payload(name, example)
    monkeypatch.setitem(REVIEWED_WHEEL_FILES, name, sha256(example).hexdigest())
    inspect_payload(name, example)
    with pytest.raises(ValueError, match="changed third-party"):
        inspect_payload(name, example + b" ")
    with pytest.raises(ValueError, match="Possible secret"):
        inspect_payload("runtime/site/httpx/other.py", example)
    with pytest.raises(ValueError, match="Possible secret"):
        inspect_payload(name, example, depth=1)
