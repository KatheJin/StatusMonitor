"""A1 entry point. Run from the checkout with python -B -S -m demo.offline.direct."""
from dataclasses import asdict
import json

from reporting.evidence_query import facts, verify
from .history import example


def run():
    item = example()
    checked = [asdict(f) for f in facts(item) if f.role in ("gateway", "both") and verify(item, f)]
    return {"evidence": asdict(item), "facts": checked}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
