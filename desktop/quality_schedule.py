"""Shared ICMP schedule. No runtime imports."""
ECHOES = ("gateway", "ref1", "ref2", "custom")
NO_REPLY = ("timeout", "unreachable")
VALID = ("reply", *NO_REPLY)


def lanes(spec):
    return {"gateway": 1, "ref1": spec["cadence"], "ref2": spec["cadence"],
            **({"custom": spec["cadence"]} if spec["custom"] else {}),
            "host": spec["hostStep"], **({"web": 60} if spec["site"] else {})}
