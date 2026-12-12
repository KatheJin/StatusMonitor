"""One approved local website measurement and an optional authenticated remote receipt."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import json
import sqlite3
import subprocess

from desktop import node_transport as transport
from reporting import remote_contract as contract
from reporting.observer_gateway import LOCAL, OBSERVER, website
from reporting.proxy_paths import probe
from reporting.remote_observer import target_digest

FAILURES = (ValueError, TypeError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError, AttributeError, OverflowError, RecursionError)


def nodes(db):
    rows = db.execute("SELECT config FROM desktop_nodes ORDER BY rowid")
    return [json.loads(row[0]) for row in rows]


def configure(db, action, data):
    db.execute("BEGIN IMMEDIATE")
    if action == "saveNode":
        node = dict(data)
        new = not node.get("id")
        if new:
            node["id"] = uuid4().hex
        transport.validate(node)
        if new:
            if db.execute("SELECT count(*) FROM desktop_nodes").fetchone()[0] >= 8:
                raise ValueError("Node limit reached")
            db.execute("INSERT INTO desktop_nodes VALUES (?,?)",(node["id"],json.dumps(node)))
        elif not db.execute("UPDATE desktop_nodes SET config=? WHERE id=?",(json.dumps(node),node["id"])).rowcount:
            raise ValueError("Unknown node")
    elif action == "deleteNode":
        if not db.execute("DELETE FROM desktop_nodes WHERE id=?",(data,)).rowcount:
            raise ValueError("Unknown node")
    return {"nodes":nodes(db)}


class Selection:
    endpoints = ()
    def __init__(self, url, node, bound):
        self.url = website(url)
        self.node = node
        contract.milliseconds(bound, 60000)
        self.bound = bound

    def plan(self, path):
        return "paired" if self.node else "website"


def node_for(runs, identifier):
    if not identifier:
        return None
    with runs.read_db() as db:
        row = db.execute("SELECT config FROM desktop_nodes WHERE id=?",(identifier,)).fetchone()
    if not row:
        raise ValueError("Unknown node")
    return transport.validate(json.loads(row[0]))


def run(selection, publish):
    from urllib.parse import urlsplit
    node, url = selection.node, selection.url
    status = "local_only"
    alias = "website"
    if node:
        status = "node_unavailable"
        publish({"status":"connecting","url":url,"node":node["label"]})
        try:
            info = transport.hello(node)
            alias = node["alias"] if node["kind"] == "ssm" else next((a for a,u in info["targets"].items() if u == url), "")
            status = "ready" if alias else "target_not_approved"
        except FAILURES:
            pass
    alias = alias or "website"
    policy = dict(scope="external", targets={alias:url})
    remote = "ec2-observer" if node and node["kind"] == "ssm" else OBSERVER
    ticket = contract.ticket(alias,target_digest(policy,alias),LOCAL,remote,"external")
    result = dict(url=url,node=node["label"] if node else None, status=status,ticket=ticket)
    publish(dict(result,progress="measuring"))
    local = other = None
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(transport.dispatch,node,ticket) if status == "ready" else None
        try:
            host = urlsplit(url).hostname
            def local_progress(stage, partial):
                publish(dict(result, progress=stage, **partial))

            sample = probe(host, url, "external", "system", None, on_stage=local_progress)
            sample["target"] = alias
            if sample["outcome"] not in contract.HTTP:
                sample["status"] = None
            candidate = dict(version=contract.VERSION,evidence_version=contract.CONTRACT,observer=LOCAL,
                             ticket_digest=contract.digest(ticket),clock_error_ms=selection.bound,sample=sample)
            contract.check_receipt(ticket,candidate,LOCAL)
            local = candidate
        except FAILURES:
            pass
        publish(dict(result,progress="waiting_remote" if pending else "finishing",local=local))
        if pending:
            try:
                candidate = pending.result()
                contract.check_receipt(ticket,candidate,remote)
                other = candidate
                status = "received"
            except FAILURES:
                status = "receipt_unconfirmed"
    result.update(status=status,progress="finished",local=local,remote=other,comparison=contract.compare(ticket,local,other))
    publish(result)
    return result


def execute(runs, key, _, selection, index):
    def save(value):
        data = {"comparison":value}
        if value.get("progress") == "finished":
            data["summary"] = {"code":value["comparison"]["comparison"]}
        with runs.db() as db:
            db.execute("UPDATE runs SET evidence=? WHERE id=?",(json.dumps(data,allow_nan=False),key))
    state = "incomplete"
    try:
        run(selection,save)
        state = "completed"
    finally:
        with runs.db() as db:
            db.execute("UPDATE runs SET state=? WHERE id=?",(state,key))
