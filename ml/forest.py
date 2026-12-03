"""Offline Isolation Forest fit and data-only scoring for http-checks-v1."""
from dataclasses import asdict, dataclass
from math import isfinite, log
from statistics import median
from struct import pack, unpack

from ml.baselines import components
from ml.evaluation import healthy_training


@dataclass(frozen=True)
class ForestConfig:
    seed: int = 314159
    n_estimators: int = 64
    max_samples: int = 128

    def __post_init__(self):
        for v, lo, hi in ((self.seed, 0, 2**32-1), (self.n_estimators, 1, 256), (self.max_samples, 2, 512)):
            if type(v) is not int or not lo <= v <= hi:
                raise ValueError("Invalid forest configuration.")


def path_adjustment(n):
    if n <= 2:
        return float(n - 1)
    return 2 * (log(n-1) + 0.5772156649015329) - 2 * (n-1) / n


class FeatureRangeError(ValueError):
    """A valid contract value cannot be represented by this scorer."""


def design(values, medians):
    # sklearn compares float32 inputs against double precision split thresholds.
    row = [medians[i] if v is None else v for i, v in enumerate(values)]
    row.extend(float(v is None) for v in values[:2])
    try:
        result = tuple(unpack("f", pack("f", x))[0] for x in row)
    except OverflowError as exc:
        raise FeatureRangeError("Feature outside float32 range.") from exc
    if not all(map(isfinite, result)):
        raise FeatureRangeError("Feature outside float32 range.")
    return result


@dataclass(frozen=True)
class Forest:
    config: ForestConfig
    medians: tuple
    sample_count: int
    trees: tuple  # Each node is (feature, threshold, left, right, training samples).

    def __post_init__(self):
        if (len(self.medians) != 5 or any(type(v) not in (int, float) or not isfinite(v) for v in self.medians)
                or len(self.trees) != self.config.n_estimators or type(self.sample_count) is not int
                or not 2 <= self.sample_count <= self.config.max_samples):
            raise ValueError("Invalid fitted forest.")
        for tree in self.trees:
            if not 1 <= len(tree) <= 2*self.sample_count-1 or tree[0][4] != self.sample_count:
                raise ValueError("Invalid tree size.")
            reached = {0}
            for i, (feature, threshold, left, right, count) in enumerate(tree):
                if (i not in reached or any(type(x) is not int for x in (left, right, feature, count))
                        or not 1 <= count <= self.sample_count or type(threshold) not in (int, float)
                        or not isfinite(threshold)):
                    raise ValueError("Invalid tree node.")
                if (left, right) == (-1, -1) and feature == -2:
                    continue
                if (not 0 <= feature < 7 or not i < left < right < len(tree) or left in reached
                        or right in reached or tree[left][4] + tree[right][4] != count):
                    raise ValueError("Invalid tree edges.")
                reached.update((left, right))

    @classmethod
    def fit(cls, fold, config=ForestConfig()):
        from sklearn.ensemble import IsolationForest

        rows = []
        for anchor in healthy_training(fold):
            values = components(anchor)
            # Exclude contaminated and indeterminate training windows even during a healthy phase.
            if values is not None and values.failure_fraction == 0:
                rows.append(values)
        columns = [[r[i] for r in rows if r[i] is not None] for i in range(5)]
        if min(map(len, columns)) < 5:
            raise ValueError("Insufficient healthy training values.")
        medians = tuple(median(c) for c in columns)
        fit = IsolationForest(n_estimators=config.n_estimators, random_state=config.seed,
                              max_samples=min(len(rows), config.max_samples), n_jobs=1, bootstrap=False)
        fit.fit([design(r, medians) for r in rows])
        trees = []
        for estimator in fit.estimators_:
            tree = estimator.tree_
            trees.append(tuple(zip(tree.feature.tolist(), tree.threshold.tolist(), tree.children_left.tolist(),
                                   tree.children_right.tolist(), tree.n_node_samples.tolist())))
        return cls(config, medians, int(fit.max_samples_), tuple(trees))

    def score(self, anchor):
        values = components(anchor)
        if values is None:
            return None
        if values.failure_fraction == 1:
            return 1.0  # Declared guard. A total outage has no successful latency to score.
        row = design(values, self.medians)
        depth_sum = 0.0
        for tree in self.trees:
            i = depth = 0
            while True:
                feature, threshold, left, right, size = tree[i]
                if left == -1:
                    depth_sum += depth + path_adjustment(size)
                    break
                i = left if row[feature] <= threshold else right
                depth += 1
        return 2 ** (-depth_sum / (len(self.trees) * path_adjustment(self.sample_count)))

    def state(self):
        return asdict(self)

    @classmethod
    def restore(cls, state):
        try:
            return cls(ForestConfig(**state["config"]), tuple(state["medians"]), state["sample_count"],
                       tuple(tuple(tuple(node) for node in tree) for tree in state["trees"]))
        except (KeyError, TypeError, IndexError, OverflowError) as exc:
            raise ValueError("Malformed forest data.") from exc
