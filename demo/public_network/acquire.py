"""Fetch only archived OONI measurements over verified HTTPS. No target requests."""
import argparse
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://api.ooni.org/api/v1/"
ROOT = Path(__file__).resolve().parents[2]
# Fixed UTC dates, convenience strata, first page. Freeze the actual UIDs outside Git.
STRATA = (("DE", "false", "2025-01-15", "2025-01-16"),
          ("IR", "true", "2025-01-15", "2025-01-16"),
          ("RU", "true", "2025-01-16", "2025-01-17"),
          ("US", "false", "2025-01-16", "2025-01-17"))
LIMIT = 5
MAX_FILE = 2_000_000
MAX_TOTAL = 50_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def query(stratum):
    cc, anomaly, start, stop = stratum
    return dict(test_name="web_connectivity", probe_cc=cc, anomaly=anomaly,
                since=start, until=stop, limit=LIMIT)


def capture(directory):
    directory = directory.resolve()
    if directory.is_relative_to(ROOT):
        raise ValueError("Choose a new private directory outside the repository")
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    opener = build_opener(NoRedirect())
    total = 0

    def download(endpoint, params, filename):
        nonlocal total
        request = Request(BASE + endpoint + "?" + urlencode(params),
                          headers={"User-Agent": "StatusMonitor-offline-benchmark/1"})
        with opener.open(request, timeout=25) as response:
            data = response.read(min(MAX_FILE, MAX_TOTAL - total) + 1)
        if len(data) > MAX_FILE or total + len(data) > MAX_TOTAL:
            raise ValueError("Archive size limit exceeded")
        total += len(data)
        (directory / filename).write_bytes(data)
        time.sleep(0.6)
        return json.loads(data)

    seen = set()
    for i, stratum in enumerate(STRATA):
        page = download("measurements", query(stratum), f"page-{i}.json")
        rows = page["results"]
        if not 0 < len(rows) <= LIMIT:
            raise ValueError("Empty or oversized selection")
        for j, row in enumerate(rows):
            uid = row["measurement_uid"]
            if not re.fullmatch(r"[A-Za-z0-9_.-]{8,100}", uid) or uid in seen:
                raise ValueError("Invalid or repeated measurement reference")
            seen.add(uid)
            raw = download("raw_measurement", {"measurement_uid": uid}, f"raw-{i}-{j}.json")
            if raw["test_name"] != "web_connectivity" or raw["report_id"] != row["report_id"]:
                raise ValueError("Measurement identity mismatch")
    print(f"Archived {len(seen)} measurements, {total} bytes including selection pages.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="new archive in a private user directory outside Git")
    capture(cli.parse_args().directory)
