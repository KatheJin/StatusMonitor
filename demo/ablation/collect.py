"""Collect two preregistered final rounds. No provider library, production writes or hypothesis filtering."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from dashboard.diagnostic_journal import private_root
from demo.faultlab.run import Study, freeze

PROTOCOL = Path(__file__).with_name("protocol.json")


def study_plan(plan, order, timing):
    by_label = {row["label"]:row for row in plan["scenarios"]}
    if len(order)!=len(by_label) or set(order)!=set(by_label):
        raise ValueError("Round must include every scheduled episode once")
    return {**plan, **timing, "scenarios":[by_label[label] for label in order]}


def collect(root, guard):
    # private_root creates and validates a fresh owner-only directory; every child inherits the ACL.
    root = private_root(root, create=True)
    protocol = json.loads(PROTOCOL.read_bytes())
    freeze(root/"registration.json",protocol)
    identities = []
    for number, order in enumerate(protocol["orders"],1):
        study = Study(root/f"round-{number}", "full", guard)
        study.plan = study_plan(study.plan,order,protocol["timing"])
        study.run()
        manifest = (study.output/"manifest.json").read_bytes()
        identities.append(dict(round=number, manifest=sha256(manifest).hexdigest()))
        print(f"Round {number} preserved", flush=True)
    freeze(root/"acquisition.json",dict(version=protocol["version"],rounds=identities,
           registration=sha256((root/"registration.json").read_bytes()).hexdigest()))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--guard-production",action="store_true")
    args=parser.parse_args()
    collect(args.directory,args.guard_production)
