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
    model = json.loads(request.content)["model"]
    return httpx.Response(200, json={"status":"completed", "model":model, "service_tier":"default",
        "usage":{"input_tokens":150,"output_tokens":18,"input_tokens_details":{"cached_tokens":0}},
        "output":[{"type":"message","role":"assistant","status":"completed",
                   "content":[{"type":"output_text","text":json.dumps({"plan":["P1"]})}]}]})


class DispatchHistory(SavedHistory):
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
