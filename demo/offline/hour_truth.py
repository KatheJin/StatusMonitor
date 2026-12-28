"""Deterministic offline sensitivity experiment with independent complete-hour truth."""
from collections import Counter
import json
from statistics import median

from desktop.history_compare import quality


def cases():
    # A complete latent RTT for each two-second slot, before removing any observations.
    # Compare against a fully observed constant 10 ms control hour.
    for profile in ("steady", "step", "early", "late", "slow_start", "slow_finish"):
        for minutes in (1, 10, 30, 45, 60):
            for keep in (2, 6, 8, 10):
                for side in ("first", "last"):
                    rtts = []
                    for slot in range(1800):
                        high = {"steady": False, "step": True, "early": slot < 420,
                                "late": slot >= 1380, "slow_start": slot < 1320,
                                "slow_finish": slot >= 480}[profile]
                        rtts.append(80 if high else 10)
                    actual = median(rtts) - 10 >= 20
                    planned = minutes * 30
                    crop = rtts[:planned] if side == "first" else rtts[-planned:]
                    observed = [v for i, v in enumerate(crop) if i % 10 < keep]
                    yield actual, minutes*60, planned, observed


def evaluate():
    scores = {k: Counter(dict(tp=0, tn=0, fp=0, fn=0, abstain=0))
              for k in ("previous", "candidate", "strict")}
    for truth, seconds, planned, seen in cases():
        valid = len(seen)
        prediction = median(seen)-10 >= 20
        for name, ok in (("previous", valid >= 3 and valid*2 >= planned),
                         ("candidate", quality(seconds, planned, valid, valid) == "ok"),
                         ("strict", seconds >= 2700 and valid*10 >= planned*9)):
            outcome = ("t" if truth == prediction else "f") + ("p" if prediction else "n")
            scores[name][outcome if ok else "abstain"] += 1
    return scores


if __name__ == "__main__":
    print(json.dumps(evaluate(), sort_keys=True))
