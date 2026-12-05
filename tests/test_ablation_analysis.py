"""Final study statistics use synthetic requests and replies only."""

from contextlib import closing
from decimal import Decimal
import json

import httpx
import pytest

from demo.ablation_primary import analysis, journal
from demo.ablation_v2 import receipts
import test_ablation_primary as primary
import test_ablation_v2 as v2

bundle = primary.bundle
sample = primary.sample
setup = primary.setup
ledger = primary.ledger


def test_conditional_denominators_and_matched_pairs():
    assert analysis.frequency([None, None]) == {"n": 0, "d": 0}
    assert analysis.frequency([True, False, None]) == {"n": 1, "d": 2}
    assert analysis.paired([True, None, False, False, True], [False, True, True, False, True]) == {
        "d": 4,
        "left_only": 1,
        "right_only": 1,
        "both": 1,
        "neither": 1,
    }


@pytest.mark.parametrize(
    "field,value",
    [("model", "other"), ("cached_input_tokens", 101), ("reasoning_tokens", 4000), ("cost_usd", "0.99")],
)
def test_settlement_is_repriced_offline(field, value):
    rec = receipts.extract(v2.envelope("{}"), 200, "req_fixture")
    assert analysis.audit_receipt(rec) == Decimal("0.0138855")
    rec[field] = value
    with pytest.raises(ValueError):
        analysis.audit_receipt(rec)


def test_finished_primary_results_keep_raw_and_final_separate(ledger, sample):
    plan, path, db = ledger
    with pytest.raises(ValueError, match="settled"):
        analysis.summarize(plan, db)
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        obj = json.loads(json.loads(request.content)["input"])
        answer = {**sample[1], "evidence_key": obj["evidence_key"]}
        raw = "{" if count == 3 else json.dumps(answer)
        response = v2.envelope(raw, partial=count == 1)
        response["id"] = f"response_{count}"
        return httpx.Response(200, json=response, headers={"x-request-id": f"request_{count}"})

    for n in range(1, 8):
        assert primary.exercise(db, plan, n, handler) == "batch_complete"
    with closing(journal.connect(path, plan, readonly=True)) as reader:
        reader.execute("BEGIN")
        report = analysis.summarize(plan, reader)
        assert reader.execute("PRAGMA query_only").fetchone()[0] == 1
    a, b, c = (plan.slots[i]["arm"] for i in (0, 1, 2))
    assert report["events"] == 21 and report["server_status"] == {"incomplete": 1, "completed": 83}
    assert report["arms"][a]["measures"]["complete"] == {"n": 20, "d": 21}
    assert report["arms"][a]["measures"]["schema_if_evaluated"] == {"n": 20, "d": 20}
    assert report["arms"][c]["measures"]["schema_if_evaluated"] == {"n": 20, "d": 21}
    assert report["arms"][a]["measures"]["wrong_attribution"]["d"] == 20
    assert report["arms"][a]["measures"]["fallback"]["n"] >= 1
    assert report["paired"][f"{a} vs {b}"]["complete"]["right_only"] == 1
    assert report["paired"][f"{a} vs {b}"]["wrong_attribution"]["d"] == 20
    assert "evidence_key" not in json.dumps(report) and "request_84" not in json.dumps(report)
    with db:
        db.execute("""UPDATE calls SET receipt=json_set(receipt,'$.request_id','request_1')
                      WHERE ordinal=2""")
    with pytest.raises(ValueError, match="duplicated"):
        analysis.summarize(plan, db)
