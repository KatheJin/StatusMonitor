"""One immutable scorer identity per consumer stream."""
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
import re
from time import perf_counter

from ml import artifacts
from ml.baselines import FixedThreshold, Scorer, components
from ml.features import FeatureResult
from ml.forest import FeatureRangeError


@dataclass(frozen=True)
class Model:
    name: str
    version: str
    key: str
    scorer: Scorer | None
    threshold: float | None
    category: str | None
    evidence_track: str


def load_model(name, version, directory, pin):
    if name == "fixed" and version == "v1" and not pin:
        return Model(name, version, "fixed:v1", FixedThreshold(), 1., None, "engineering_reference")
    if name != "forest" or not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("Expected fixed v1 or a versioned, independently pinned forest.")
    artifacts.file_path(Path(directory), version)  # validate version before making it a stream identity
    key = f"forest:{version}:{pin}"
    try:
        scorer, meta = artifacts.load(directory, version, trusted_sha256=pin)
        return Model(name, version, key, scorer, meta["threshold"], None, meta["evidence_track"])
    except FileNotFoundError:
        category = "artifact_missing"
    except artifacts.ArtifactIntegrityError:
        category = "integrity_failure"
    except artifacts.ArtifactCompatibilityError:
        category = "incompatible_contract"
    except (ValueError, RecursionError, OverflowError):
        category = "malformed_artifact"
    except OSError:
        category = "artifact_io"
    return Model(name, version, key, None, None, category, "unverified")


@dataclass(frozen=True)
class Outcome:
    status: str
    category: str | None = None
    score: float | None = None
    anomaly: bool | None = None
    latency_ms: float | None = None

    @property
    def retry(self):
        return self.status in ("temporary_failure", "model_unavailable")


def predict(model: Model, feature: FeatureResult):
    try:
        values = components(feature)
    except ValueError:
        return Outcome("invalid_input", "feature_contract")
    if feature.status == "insufficient_data":
        return Outcome("insufficient_data", feature.reason)
    if values is None:
        return Outcome("invalid_input", feature.reason or "missing_outcome")
    if model.scorer is None:
        return Outcome("model_unavailable", model.category)
    started = perf_counter()
    try:
        score = model.scorer.score(feature)
        if type(score) not in (int, float) or not isfinite(score) or score < 0:
            raise ValueError("Scorer output violates the contract.")
    except FeatureRangeError:
        return Outcome("invalid_input", "feature_range", latency_ms=(perf_counter()-started)*1000)
    except Exception:
        return Outcome("temporary_failure", "scoring_error", latency_ms=(perf_counter()-started)*1000)
    anomaly = score >= model.threshold
    return Outcome("anomaly" if anomaly else "normal", score=score, anomaly=anomaly,
                   latency_ms=(perf_counter()-started)*1000)


def evidence(feature, members, model):
    return dict(anchor_us=feature.anchor_us, member_ids=members, feature_status=feature.status,
                quality=asdict(feature.quality) if feature.quality else None,
                values=feature.values._asdict() if feature.values else None,
                evidence_track=model.evidence_track, quality_approved=False)
