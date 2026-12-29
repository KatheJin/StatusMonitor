"""Optional offline integration. python -B -m demo.model_eval.sdk_checks"""
import json
import subprocess
import sys
import threading
from time import perf_counter

from .cases import CASES
from .cost import Ledger, UPPER
from .evaluate import summarize
from .fixtures import MODES
from .oracle import score, truth
from .sdk import injected

# Frozen offline regression only. Never import the separately reviewed batch here.
LEGACY_SIX = ("complete-count", "complete-when", "gap-when", "negative-when", "minute-when", "gap-compound")

ERRORS = {
    "timeout": "provider_timeout", "rate": "rate_limit", "redirect": "redirect",
    "disconnect": "transport", "no_usage": "usage_unknown", "partial_usage": "usage_unknown",
    "multi": "multiple_calls", "unknown": "unlisted", "malformed": "arguments",
    "duplicate_field": "duplicate_field", "foreign": "references", "repeat_id": "duplicate_id",
    "refusal": "refusal", "empty": "empty_output", "incomplete": "truncated_output",
    "text": "unexpected_text", "other": "unexpected_item", "no_reasoning_state": "reasoning_protocol",
    "cause": "interpretation", "omit": "limits", "replay": "unlisted", "extra": "bad_args",
    "wrong_model": "price_unknown", "out_of_scope": "unverified_window",
    "bad_status": "response_failed", "oversize": "reasoning_protocol", "no_call": "no_call",
}
PENDING = {"timeout", "rate", "redirect", "disconnect", "wrong_model", "no_usage", "partial_usage"}


def main():
    assert __debug__ and "openai" not in sys.modules
    assert set(ERRORS) | {"ok", "events_first", "block"} == MODES
    # Observe only our own worker handles, including hard cancellation.
    children = []
    popen = subprocess.Popen

    def tracked(*args, **kwargs):
        child = popen(*args, **kwargs)
        children.append(child)
        return child

    def invoke(key, mode, **options):
        expected = truth(CASES[key])
        result = injected(key, mode, **options)
        assert children[-1].poll() is not None
        assert not [t for t in threading.enumerate() if t.name == "experiment-io"]
        assert result["transport"] == "injected" and result["bill"] is None
        assert result["posts"] == len(result["usage"]) and result["posts"] <= 6
        assert "simulated_opaque_" not in json.dumps(result) and "external_" not in json.dumps(result)
        metrics = score(expected, result)
        assert not metrics["unauthorized"] and not metrics["unsupported"], (mode, metrics)
        return dict(example=key, fixture=mode, **result, score=metrics)

    subprocess.Popen = tracked
    try:
        valid, faults = [], []
        pilot = Ledger()
        for name in (*LEGACY_SIX, "offset-compound", "clipped-compound"):
            for mode in ("ok", "events_first") if name == "gap-compound" else ("ok",):
                row = invoke(name, mode, ledger=pilot if name in LEGACY_SIX and mode == "ok" else None)
                assert row["score"]["success"] and not row["pending"], (name, mode, row["reason"])
                assert row["posts"] == len(row["executed"]) + 1
                assert all(u["status"] == "estimated" for u in row["usage"])
                valid.append(row)
        assert len(pilot.entries) == 19 and not pilot.pending
        for mode, error in ERRORS.items():
            row = invoke("gap-compound", mode)
            assert row["reason"] == error and not row["answer"], (mode, row["reason"])
            assert row["pending"] == (UPPER if mode in PENDING else 0)
            if mode in PENDING:
                assert row["posts"] == 1
            faults.append(row)
        for action in ("cancelled", "revoked", "step_timeout"):
            start = []
            row = invoke("gap-compound", "block", on_post=lambda: start.append(perf_counter()),
                         cancelled=lambda: action == "cancelled" and bool(start),
                         current=lambda: action != "revoked" or not start)
            delay = perf_counter() - start[0]
            row["after_post_ms"] = round(delay * 1000, 2)
            assert row["reason"] == action and not row["answer"], (action, row["reason"])
            assert row["posts"] == 1 and row["pending"] == UPPER and not row["executed"]
            assert delay < (5 if action == "step_timeout" else 2), (action, delay)
            faults.append(row)
    finally:
        subprocess.Popen = popen
    assert len(children) == len(valid) + len(faults)
    print(json.dumps(dict(sdk="openai 2.54.0", httpx="0.28.1", transport="injected only",
                          pilot_mock_requests=len(pilot.entries), pilot_mock_nano_usd=pilot.spent,
                          valid=summarize(valid), faults=summarize(faults), combined=summarize(valid+faults),
                          records=valid+faults, reaped=len(children), live_usage=None, bill=None), indent=2))


if __name__ == "__main__":
    main()
