"""Fail-closed deployment identity shared by the migration, installer and worker."""
from dataclasses import dataclass
import os
from pathlib import Path
import re


def positive(value, maximum):
    if not re.fullmatch(r"[1-9][0-9]{0,19}", value) or int(value) > maximum:
        raise ValueError("Invalid shadow authorization number.")
    return int(value)


@dataclass(frozen=True)
class Deployment:
    database: str
    role: str
    cluster: str | None = None
    monitor: int | None = None
    revision: int | None = None
    first: int | None = None
    last: int | None = None

    @property
    def production(self):
        return self.cluster is not None

    @property
    def scope(self):
        return self.monitor, self.revision, self.first, self.last


def settings(env=None):
    env = os.environ if env is None else env
    mode = env.get("SHADOW_MODE", "lab")
    if mode == "lab":
        return Deployment("sm_shadow_lab", "sm_shadow_worker")
    if mode != "production" or env.get("SHADOW_ENABLED") != "1":
        raise ValueError("Production shadow requires explicit authorization.")
    if (env.get("SHADOW_SCORER", "fixed"), env.get("SHADOW_VERSION", "v1"),
            env.get("SHADOW_SHA256", "")) != ("fixed", "v1", ""):
        raise ValueError("Only the fixed v1 engineering reference is permitted in production shadow.")
    cluster = str(positive(env.get("SHADOW_CLUSTER_ID", ""), 2**64-1))
    def number(key):
        return positive(env.get(key, ""), 2**31-1)
    first = number("SHADOW_FIRST_ID")
    last = None if env.get("SHADOW_LAST_ID") == "tail" else number("SHADOW_LAST_ID")
    if last is not None and last < first:
        raise ValueError("Reversed shadow authorization range.")
    return Deployment("statusmonitor", "sm_shadow_prod", cluster, number("SHADOW_MONITOR_ID"),
                      number("SHADOW_REVISION"), first, last)


def password(deployment):
    if deployment.production:
        value = Path(os.environ["SHADOW_PASSWORD_FILE"]).read_text(encoding="utf-8").rstrip("\r\n")
        if not value:
            raise ValueError("Empty shadow login secret.")
        return value
    return os.environ["SHADOW_DB_PASSWORD"]
