"""Immutable local forest artifacts. Trust the manifest digest through a separate channel."""
from hashlib import sha256
from hmac import compare_digest
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
from tempfile import NamedTemporaryFile

from ml.features import FEATURE_VERSION, FeatureVector
from ml.forest import Forest


FORMAT = "statusmonitor-forest-json-v1"
MAX_BYTES = 12 * 1024 * 1024


class ArtifactIntegrityError(ValueError):
    pass


class ArtifactCompatibilityError(ValueError):
    pass


def encoded(obj):
    return json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def file_path(directory, model_version):
    if not isinstance(model_version, str) or not re.fullmatch(r"v[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}", model_version):
        raise ValueError("Use a numeric model version such as v1.0.0.")
    return Path(directory) / (model_version + ".json")


def validate(meta):
    if meta["feature_schema"] != FEATURE_VERSION or tuple(meta["feature_order"]) != FeatureVector._fields:
        raise ArtifactCompatibilityError("Incompatible feature contract.")
    if (meta["format"] != FORMAT or meta["preprocessing"] != "training medians and two latency missing indicators"
            or meta["all_down_score"] != 1.
            or (meta["estimator"], meta["max_features"], meta["bootstrap"], meta["n_jobs"])
            != ("sklearn.ensemble.IsolationForest", 1., False, 1)):
        raise ArtifactCompatibilityError("Incompatible scorer contract.")
    if (not re.fullmatch("[0-9a-f]{40}", meta["source_commit"])
            or not re.fullmatch("[0-9a-f]{64}", meta["training_sha256"])
            or not isinstance(meta["dataset_id"], str) or not meta["dataset_id"].strip()
            or meta["evidence_track"] not in ("synthetic", "virtual_cadence", "controlled_observed")
            or type(meta["threshold"]) not in (float, int) or not 0 < meta["threshold"] <= 1
            or not isinstance(meta["evaluation"], dict) or not meta["evaluation"]
            or not isinstance(meta["dependencies"], dict)
            or not all(isinstance(meta["dependencies"].get(k), str) for k in
                       ("python", "scikit-learn", "numpy", "scipy", "joblib", "threadpoolctl"))):
        raise ValueError("Invalid artifact metadata.")


def save(directory, model_version, model, *, dataset_id, evidence_track, training_sha256,
         source_commit, threshold, evaluation):
    path = file_path(directory, model_version)
    state = model.state()
    deps = {k: version(k) for k in ("scikit-learn", "numpy", "scipy", "joblib", "threadpoolctl")}
    meta = dict(format=FORMAT, model_version=model_version, feature_schema=FEATURE_VERSION,
                feature_order=FeatureVector._fields, dataset_id=dataset_id, evidence_track=evidence_track,
                training_sha256=training_sha256, source_commit=source_commit, threshold=threshold,
                evaluation=evaluation, dependencies=dict(python=platform.python_version(), **deps),
                estimator="sklearn.ensemble.IsolationForest", bootstrap=False, max_features=1.0, n_jobs=1,
                preprocessing="training medians and two latency missing indicators",
                all_down_score=1.0, forest_sha256=sha256(encoded(state)).hexdigest())
    validate(meta)
    data = encoded(dict(metadata=meta, forest=state))
    if len(data) > MAX_BYTES:
        raise ValueError("Oversize artifact.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Publish the completed file exclusively, including across concurrent writers.
        try:
            if os.name == "nt":
                temp.rename(path)  # Windows rename fails if the destination exists.
            else:
                os.link(temp, path)
        except FileExistsError:
            # An exact repeat can reuse its immutable version. Never replace another fit.
            with path.open("rb") as existing:
                if existing.read(MAX_BYTES + 1) != data:
                    raise ValueError("Model version already identifies a different artifact.") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return sha256(data).hexdigest()


def load(directory, model_version, *, trusted_sha256):
    if not isinstance(trusted_sha256, str) or not re.fullmatch("[0-9a-f]{64}", trusted_sha256):
        raise ValueError("An independently trusted SHA-256 digest is required.")
    with file_path(directory, model_version).open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or not compare_digest(sha256(data).hexdigest(), trusted_sha256):
        raise ArtifactIntegrityError("Untrusted or damaged artifact.")
    try:
        artifact = json.loads(data)
        meta, state = artifact["metadata"], artifact["forest"]
        validate(meta)
        if (meta["model_version"] != model_version
                or not compare_digest(sha256(encoded(state)).hexdigest(), meta["forest_sha256"])):
            raise ArtifactIntegrityError("Forest identity mismatch.")
        return Forest.restore(state), meta
    except (KeyError, TypeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed artifact.") from exc
