"""Single-series, independently labelled offline evaluation in UTC epoch microseconds."""
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from statistics import median

from ml.baselines import FixedThreshold, MedianMAD, Scorer
from ml.features import Check, FeatureResult, replay
from ml.window import LOOKBACK, MINUTE, formal_source


@dataclass(frozen=True)
class Series:
    dataset_id: str
    dataset_kind: str
    monitor_id: int
    revision: int

    def __post_init__(self):
        if not isinstance(self.dataset_id, str) or not self.dataset_id.strip() or self.dataset_kind not in (
                "synthetic", "controlled", "natural"):
            raise ValueError("A declared dataset identity and provenance are required.")
        if (type(self.monitor_id) is not int or self.monitor_id <= 0
                or type(self.revision) is not int or self.revision <= 0):
            raise ValueError("A positive monitor ID and revision are required.")


@dataclass(frozen=True)
class Event:
    event_id: str
    start_us: int
    end_us: int
    mechanism: str
    evidence_ref: str

    def __post_init__(self):
        if (type(self.start_us) is not int or type(self.end_us) is not int or self.end_us <= self.start_us
                or not all(isinstance(s, str) and s.strip() for s in (self.event_id, self.mechanism, self.evidence_ref))):
            raise ValueError("An event requires a nonempty interval, ID, mechanism and independent evidence.")


@dataclass(frozen=True)
class Ledger:
    series: Series
    reviewed_from_us: int
    reviewed_to_us: int
    review_ref: str  # independent attestation for healthy time as well as injected events
    events: tuple[Event, ...]


@dataclass(frozen=True)
class Split:
    start_us: int
    validation_us: int
    test_us: int
    end_us: int

    def intervals(self):
        bounds = (self.start_us, self.validation_us, self.test_us, self.end_us)
        if any(type(t) is not int for t in bounds) or any(b - a <= LOOKBACK for a, b in zip(bounds, bounds[1:])):
            raise ValueError("Each chronological partition must exceed the feature lookback.")
        return tuple(zip(("train", "validation", "test"), bounds, bounds[1:]))


@dataclass(frozen=True)
class Fold:
    name: str
    start_us: int  # first admissible anchor after purging the lookback
    end_us: int
    anchors: tuple[FeatureResult, ...]
    events: tuple[Event, ...]
    purged: int


def partition(checks: Iterable[Check], series: Series, ledger: Ledger, split: Split):
    intervals = split.intervals()
    if (ledger.series != series or not ledger.review_ref or ledger.reviewed_from_us > split.start_us
            or ledger.reviewed_to_us < split.end_us):
        raise ValueError("Independent label coverage must include the entire study and match its series.")
    events = sorted(ledger.events, key=lambda e: e.start_us)
    if len({e.event_id for e in events}) != len(events) or any(
            a.end_us > b.start_us for a, b in zip(events, events[1:])):
        raise ValueError("Overlapping or duplicate labels.")
    for event in events:
        if event.end_us <= split.start_us or event.start_us >= split.end_us:
            continue
        if not any(lo + LOOKBACK <= event.start_us and event.end_us <= hi for _, lo, hi in intervals):
            raise ValueError("Move the split: an event crosses a boundary or its warm-up interval.")

    rows = [r for r in checks if r.monitor_id == series.monitor_id and r.config_revision == series.revision
            and formal_source(r.source, r.config_revision) and r.us is not None
            and split.start_us <= r.us < split.end_us]
    if len({r.id for r in rows}) != len(rows):
        raise ValueError("Duplicate primary key in study.")
    rows.sort(key=lambda r: (r.us, r.id))
    folds = []
    previous_max_id = None
    for name, lo, hi in intervals:
        members = [r for r in rows if lo <= r.us < hi]
        if members:
            if previous_max_id is not None and min(r.id for r in members) <= previous_max_id:
                raise ValueError("Check ID order crosses a chronological split.")
            previous_max_id = max(r.id for r in members)
        # Reset feature history at every boundary, then remove even partially overlapping lookbacks.
        start = lo + LOOKBACK
        kept = tuple(r for r in replay(members) if r.anchor_us >= start)
        labels = tuple(e for e in events if start <= e.start_us and e.end_us <= hi)
        folds.append(Fold(name, start, hi, kept, labels, len(members) - len(kept)))
    return tuple(folds)


def healthy_training(fold: Fold):
    if fold.name != "train":
        raise ValueError("Fit only on the training partition.")
    for row in fold.anchors:
        if not any(e.start_us <= row.anchor_us and row.anchor_us - LOOKBACK < e.end_us for e in fold.events):
            yield row


@dataclass(frozen=True)
class Observation:
    time_us: int
    score: float | None


@dataclass(frozen=True)
class Metrics:
    anchors: int
    purged_anchors: int
    scorable: int
    coverage: float | None
    healthy_scorable: int
    event_scorable: int
    events: int
    detected: int
    recall: float | None
    delays_seconds: dict[str, float | None]
    median_delay_seconds: float | None
    false_alerts: int
    duplicate_alerts: int
    healthy_days: float
    false_alerts_per_healthy_day: float | None
    reviewed_monitor_days: float
    false_alerts_per_monitor_day: float | None


@dataclass(frozen=True)
class ScoredFold:
    fold: Fold
    observations: tuple[Observation, ...]

    def __post_init__(self):
        previous = self.fold.start_us
        for row in self.observations:
            if not previous <= row.time_us < self.fold.end_us:
                raise ValueError("Scores must be chronological and inside their scoring partition.")
            if row.score is not None and not isfinite(row.score):
                raise ValueError("Scorer returned a non-finite value.")
            previous = row.time_us


def score_fold(model: Scorer, fold: Fold):
    observations = tuple(Observation(a.anchor_us, model.score(a)) for a in fold.anchors)
    return ScoredFold(fold, observations)


def evaluate(scored: ScoredFold, threshold: float) -> Metrics:
    if not isfinite(threshold) or threshold <= 0:
        raise ValueError("Threshold must be finite and positive.")
    fold = scored.fold
    delays = {e.event_id: None for e in fold.events}
    false = duplicates = scorable = event_scorable = 0
    last_positive = None
    for r in scored.observations:
        scorable += r.score is not None
        event = next((e for e in fold.events if e.start_us <= r.time_us < e.end_us), None)
        event_scorable += r.score is not None and event is not None
        if r.score is None or r.score < threshold:
            last_positive = None
            continue
        onset = last_positive is None or r.time_us - last_positive > 2 * MINUTE
        last_positive = r.time_us
        if onset:
            if event is None:
                false += 1
            elif delays[event.event_id] is None:
                delays[event.event_id] = (r.time_us - event.start_us) / 1_000_000
            else:
                duplicates += 1
    observed = [d for d in delays.values() if d is not None]
    n = len(scored.observations)
    event_us = sum(e.end_us - e.start_us for e in fold.events)
    days = (fold.end_us - fold.start_us - event_us) / (1440 * MINUTE)
    reviewed_days = (fold.end_us - fold.start_us) / (1440 * MINUTE)
    healthy_scorable = scorable - event_scorable
    return Metrics(
        anchors=n, purged_anchors=fold.purged, scorable=scorable, coverage=scorable / n if n else None,
        healthy_scorable=healthy_scorable, event_scorable=event_scorable,
        events=len(delays), detected=len(observed), recall=len(observed) / len(delays) if delays else None,
        delays_seconds=delays, median_delay_seconds=median(observed) if observed else None,
        false_alerts=false, duplicate_alerts=duplicates, healthy_days=days,
        false_alerts_per_healthy_day=false / days if days and healthy_scorable else None,
        reviewed_monitor_days=reviewed_days,
        false_alerts_per_monitor_day=false / reviewed_days if reviewed_days and scorable else None,
    )


def calibrate(validation: ScoredFold, thresholds: Iterable[float], *, max_false_alerts: int):
    if validation.fold.name != "validation" or type(max_false_alerts) is not int or max_false_alerts < 0:
        raise ValueError("Calibrate on validation with a nonnegative false alert budget.")
    best = None
    for t in thresholds:
        metrics = evaluate(validation, t)
        if not metrics.event_scorable or not metrics.healthy_scorable:
            raise ValueError("Calibration needs scored anchors in reviewed healthy and event time.")
        if metrics.false_alerts <= max_false_alerts:
            delay = metrics.median_delay_seconds
            rank = (metrics.detected, -metrics.false_alerts, -(delay if delay is not None else float("inf")), t)
            if best is None or rank > best[0]:
                best = (rank, t, metrics)
    if best is None:
        raise ValueError("No candidate threshold satisfies the validation alert budget.")
    return best[1], best[2]


def compare(checks, series, ledger, split, *, thresholds=(0.5, 1., 2., 3., 5.), max_false_alerts=0):
    """Freeze both baselines and thresholds before evaluating their common test anchors."""
    train, validation, test = partition(checks, series, ledger, split)
    candidates = tuple(thresholds)
    fixed = FixedThreshold()
    models = {"fixed_calibrated": fixed, "median_mad": MedianMAD.fit(healthy_training(train))}
    selected = {name: calibrate(score_fold(model, validation), candidates, max_false_alerts=max_false_alerts)
                for name, model in models.items()}
    # Retain the predeclared engineering thresholds as a separate, untuned reference.
    selected["fixed"] = (1., evaluate(score_fold(fixed, validation), 1.))
    models["fixed"] = fixed
    results = {}
    for name, model in models.items():
        threshold, metrics = selected[name]
        results[name] = dict(threshold=threshold, validation=metrics, test=evaluate(score_fold(model, test), threshold))
    return results
