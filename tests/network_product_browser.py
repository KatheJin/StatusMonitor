"""Loopback browser fixture. Uses synthetic archive entries and a fixed in-memory HTTP response."""
import asyncio
from pathlib import Path
import sys

import httpx
import uvicorn

from dashboard.api import create_app
from dashboard.data import Snapshot
from dashboard.demo import populate
from dashboard.network_product import Product, ProductJournal
from dashboard.network_runs import sessions
from dashboard.network_sender import consume
from dashboard.service import Workspace
from test_network_assessment import seed
from test_network_product import envelope, no_key


def serve(root, assets):
    root = Path(root)
    history = root / "sample"
    seed(history)
    journal = ProductJournal(root / "journal", create=True)
    path, host, paths = populate(root)
    with sessions(history, "lab") as runs:
        def dispatch(ticket):
            reply = httpx.MockTransport(lambda request: httpx.Response(200,json=envelope({"plan":["P1","invented"]})))
            asyncio.run(consume(journal,runs,ticket,no_key,transport=reply))
        app = create_app(Workspace(Snapshot(path),host,paths),port=18772,dist=assets,network=runs,
                         network_product=Product(journal.root,lambda:(root/"fixture-configured").exists(),dispatch))
        uvicorn.run(app,host="127.0.0.1",port=18772,access_log=False,proxy_headers=False)


if __name__=="__main__":
    serve(*sys.argv[1:])
