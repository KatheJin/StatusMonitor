"""Offline scorers for http-checks-v1. Large scores indicate stronger evidence."""
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from statistics import median
from typing import Protocol

from ml.features import FEATURE_VERSION, FeatureResult, FeatureVector


class Scorer(Protocol):
    def score(self, anchor: FeatureResult) -> float | None:
        """Return a finite severity, or None when this anchor cannot be scored."""
        ...


def components(anchor: FeatureResult) -> FeatureVector | None:
    if anchor.version != FEATURE_VERSION or anchor.scope != "formal" or not anchor.config_revision or anchor.config_revision < 1:
        raise ValueError("Expected formal http-checks-v1 features with positive revision.")
    if anchor.status in ("insufficient_data", "ineligible"):
        return None
    values = anchor.values
    if values is None or values.failure_fraction is None:
        return None
    if any(v is not None and not isfinite(v) for v in values):
        raise ValueError("Non-finite feature value.")
    return values


def positive_scales(scales):
    if len(scales) != len(FeatureVector._fields) or any(not isfinite(v) or v <= 0 for v in scales):
        raise ValueError("Supply five positive finite feature scales.")


def severity(value):
    if not isfinite(value):
        raise ValueError("Severity is outside the finite scoring range.")
    return value


@dataclass(frozen=True)
class FixedThreshold:
    # Milliseconds for latency and its recent increase, fractions for the other three.
    scales: tuple[float, ...] = (500, 200, 0.2, 0.1, 0.1)

    def __post_init__(self):
        positive_scales(self.scales)

    def score(self, anchor: FeatureResult) -> float | None:
        values = components(anchor)
        if values is None:
            return None
        return severity(max(max(0., value) / scale for value, scale in zip(values, self.scales)
                            if value is not None))


@dataclass(frozen=True)
class MedianMAD:
    """One-sided robust deviations from a frozen healthy training reference."""
    center: tuple[float, ...]
    scale: tuple[float, ...]

    def __post_init__(self):
        positive_scales(self.scale)
        if len(self.center) != len(self.scale) or not all(map(isfinite, self.center)):
            raise ValueError("Invalid fitted location.")

    @classmethod
    def fit(cls, healthy_training: Iterable[FeatureResult], *, min_samples=5,
            floors=(10., 10., 0.02, 0.02, 0.02)):
        positive_scales(floors)
        if min_samples < 2:
            raise ValueError("At least two training observations per component are required.")
        columns = [[] for _ in FeatureVector._fields]
        for row in healthy_training:
            values = components(row)
            if values is not None:
                for column, value in zip(columns, values):
                    if value is not None:
                        column.append(value)
        if min(map(len, columns)) < min_samples:
            raise ValueError("Insufficient healthy training support for a feature.")
        center = tuple(median(col) for col in columns)
        scales = tuple(max(floor, 1.4826 * median(abs(v-mid) for v in col))
                       for floor, mid, col in zip(floors, center, columns))
        return cls(center, scales)

    def score(self, anchor: FeatureResult) -> float | None:
        values = components(anchor)
        if values is None:
            return None
        return severity(max(max(0., v - mid) / scale for v, mid, scale in zip(values, self.center, self.scale)
                            if v is not None))
