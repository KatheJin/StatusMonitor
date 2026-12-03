"""Compare four predeclared scorers on one set of purged, labelled partitions."""
from dataclasses import asdict
from hashlib import sha256
from statistics import median
from time import perf_counter_ns, process_time_ns
import tracemalloc

from ml.artifacts import encoded
from ml.baselines import FixedThreshold, MedianMAD
from ml.evaluation import Observation, ScoredFold, calibrate, evaluate, healthy_training
from ml.forest import Forest, ForestConfig
from ml.window import MINUTE


def measure(operation):
    # Wall/CPU include Python allocation tracking. Native allocations are outside its scope.
    tracemalloc.start()
    wall = perf_counter_ns()
    cpu = process_time_ns()
    try:
        result = operation()
        return result, dict(wall_ms=(perf_counter_ns()-wall)/1e6,
                            cpu_ms=(process_time_ns()-cpu)/1e6,
                            peak_python_bytes=tracemalloc.get_traced_memory()[1])
    finally:
        tracemalloc.stop()


def score(model, fold, visible):
    points = []
    for anchor in fold.anchors:
        t = visible[anchor.check_id]
        if t < anchor.anchor_us:
            raise ValueError("Result visible before its anchor.")
        points.append(Observation(t, model.score(anchor)))
    return ScoredFold(fold, tuple(points))


def grouped(metrics, events):
    results = {}
    for mechanism in sorted({e.mechanism for e in events}):
        delays = [metrics.delays_seconds[e.event_id] for e in events if e.mechanism == mechanism]
        hits = [d for d in delays if d is not None]
        results[mechanism] = dict(events=len(delays), detected=len(hits), recall=len(hits)/len(delays),
                                  delays_seconds=delays, median_delay_seconds=median(hits) if hits else None)
    return results


def run_comparison(folds, visible, plan):
    train, validation, test = folds
    training = tuple(a for a in healthy_training(train)
                     if a.values is not None and a.values.failure_fraction == 0)
    training_digest = sha256(encoded([asdict(a) for a in training])).hexdigest()
    forest_config = ForestConfig(**{k: plan["forest"][k] for k in ("seed", "n_estimators", "max_samples")})
    factories = dict(fixed=FixedThreshold, fixed_calibrated=FixedThreshold,
                     median_mad=lambda: MedianMAD.fit(training), isolation_forest=lambda: Forest.fit(train, forest_config))
    selected = {}
    report = {}
    budget = plan["validation_false_alert_budget"]
    for name, factory in factories.items():
        model, fit_cost = measure(factory)
        val = score(model, validation, visible)
        if name == "fixed":
            threshold = plan["fixed_reference_threshold"]
            metrics = evaluate(val, threshold)
        else:
            grid = plan["threshold_grids"][name]
            if all(evaluate(val, t).false_alerts > budget for t in grid):
                report[name] = dict(status="no_threshold_within_budget", fit=fit_cost)
                continue
            threshold, metrics = calibrate(val, grid, max_false_alerts=budget)
        selected[name] = model, threshold
        report[name] = dict(status="selected", threshold=threshold, validation=asdict(metrics),
                            validation_within_budget=metrics.false_alerts <= budget, fit=fit_cost)
    for name, (model, threshold) in selected.items():
        scored, cost = measure(lambda: score(model, test, visible))
        metrics = evaluate(scored, threshold)
        cost["wall_ms_per_anchor"] = cost["wall_ms"]/len(scored.observations) if scored.observations else None
        test_metrics = asdict(metrics)
        reviewed_days = (test.end_us-test.start_us) / (1440*MINUTE)
        test_metrics.update(reviewed_monitor_days=reviewed_days,
                            false_alerts_per_monitor_day=metrics.false_alerts/reviewed_days if metrics.scorable else None)
        report[name].update(test=test_metrics, by_mechanism=grouped(metrics, test.events), inference=cost)
    return report, selected, training_digest
