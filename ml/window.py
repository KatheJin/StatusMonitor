"""Point-in-time window contract shared by readiness and feature extraction."""
from collections import deque
from dataclasses import dataclass

MINUTE = 60_000_000  # integer UTC microseconds
LOOKBACK = 15 * MINUTE
MIN_COVERED_MINUTES = 10


def utc_minute(us: int) -> int:
    return us // MINUTE


def has_coverage(minutes: int) -> bool:
    return minutes >= MIN_COVERED_MINUTES


def formal_source(source: str | None, revision: int | None) -> bool:
    return source == "automatic" and revision is not None and revision > 0


@dataclass(frozen=True, slots=True)
class WindowAt:
    us: int
    check_id: int

    @property
    def lower(self) -> int:
        return self.us - LOOKBACK

    def contains(self, us: int, check_id: int) -> bool:
        return self.lower < us <= self.us and check_id <= self.check_id


class MinuteWindow:
    """Coverage-only accumulator for one series sorted by (time, ID)."""
    def __init__(self):
        self.minutes = {}

    def eligible(self, us, check_id):
        anchor = WindowAt(us, check_id)
        for minute, queue in list(self.minutes.items()):
            while queue and queue[0][0] <= anchor.lower:
                queue.popleft()
            if not queue:
                del self.minutes[minute]
        queue = self.minutes.setdefault(utc_minute(us), deque())
        # A newer point with a smaller ID outlives the old one and admits more anchors.
        while queue and queue[-1][1] >= check_id:
            queue.pop()
        queue.append((us, check_id))
        return has_coverage(sum(anchor.contains(*q[0]) for q in self.minutes.values()))
