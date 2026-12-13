"""Independent one-ticket desktop sender. No credential travels through the window API."""
import asyncio
import json
import os
import sys
from desktop.activity import active
import httpx
from dashboard.network_key import load
from dashboard.network_product import ProductJournal, SavedHistory
from dashboard.network_sender import consume
from desktop.features import root


def fixture(request):
    body = json.loads(request.content)
    model = body["model"]
    wire = json.loads(body["input"])
    answer = {"plan": ["P1"]}
    if "language" in wire:
        # Only a canned response for the hosted 503/200 offline fixture.
        finding = wire["findings"]["H1"]
        answer = {"report": dict(finding="H1", option="P1", order="advice_first",
            supporting="|".join(finding["supporting"]), contrary="|".join(finding["contrary"]),
            knowledge="|".join(finding["knowledge"]),
            text=("In this simulated test, the recorded response was HTTP 503. "
                  "Another request returned HTTP 200, so a complete outage is unproven."),
            advice=("One area to examine is the service or an intermediary. "
                    "Compare HTTP status codes for the same service around that time."),
            limit="For now, internet access was not tested and the cause remains unknown.")}
    return httpx.Response(200, json={"status":"completed", "model":model, "service_tier":"default",
        "usage":{"input_tokens":150,"output_tokens":18,"input_tokens_details":{"cached_tokens":0}},
        "output":[{"type":"message","role":"assistant","status":"completed",
                   "content":[{"type":"output_text","text":json.dumps(answer)}]}]})


class DispatchHistory(SavedHistory):
    def series_plan(self, run, model, language):
        from dashboard.diagnostic_journal import private_root
        from desktop.monitor import FILES
        from desktop.series_report import prepare
        directory = private_root(root() / "Monitoring", allowed_files=FILES)
        return prepare(directory / "series.db", run, model, language)

    def report(self, key):
        with self.db() as db:
            if db.execute("SELECT 1 FROM desktop_restored WHERE id=?", (key,)).fetchone():
                raise ValueError("Restored report is read-only")
        return super().report(key)


def main(args):
    if len(args) != 2 or args[0] not in ("mock","openai") or os.name != "nt":
        return 2
    mock = args[0] == "mock"
    journal = ProductJournal(root()/("Simulation" if mock else "AI"))
    asyncio.run(consume(journal, DispatchHistory(root()/"History"), args[1], lambda: load(root()/"Credentials"),
                        transport=httpx.MockTransport(fixture) if mock else None))
    return 0


if __name__ == "__main__":
    with active():
        sys.exit(main(sys.argv[1:]))
