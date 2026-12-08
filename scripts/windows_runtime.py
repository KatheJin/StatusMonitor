"""Read-only health probes and lifecycle of the existing Docker Desktop deployment."""
import argparse
import ast
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import time

from reporting.host_history import check
from reporting.local_network import local_file


CORE = "statusmonitor"
SHADOW = "statusmonitor-shadow"
ORDER = ("db", "api", "worker", "prometheus", "grafana", "ai-worker")
REVISIONS = {"core": "a02_incidents", "shadow": "s02_scope"}
VOLUME = "statusmonitor_postgres_data"
ENGINE = "npipe:////./pipe/dockerDesktopLinuxEngine"
HEALTH = '{{with index .State "Health"}}{{.Status}}{{end}}'


class RuntimeFailure(RuntimeError):
    pass


def docker(*args, timeout=15):
    try:
        result = subprocess.run(["docker", "--host", ENGINE, *args], capture_output=True,
                                timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeFailure(f"Docker {args[0]} failed or timed out; check Docker Desktop and the service state.") from exc
    return result.stdout


@dataclass(frozen=True)
class Container:
    id: str
    project: str
    service: str
    oneoff: str
    state: str
    health: str
    image: str
    volume: str


def inventory():
    template = '|'.join(['{{.Id}}', '{{index .Config.Labels "com.docker.compose.project"}}',
                         '{{index .Config.Labels "com.docker.compose.service"}}',
                         '{{index .Config.Labels "com.docker.compose.oneoff"}}', '{{.State.Status}}',
                         HEALTH, '{{.Image}}',
                         '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}'])
    managed, extra = {}, []
    for project in (CORE, SHADOW):
        ids = docker("ps", "-aq", "--no-trunc", "--filter", f"label=com.docker.compose.project={project}").decode().split()
        if not ids:
            continue
        for line in docker("inspect", "--format", template, *ids).decode().splitlines():
            row = Container(*line.split("|"))
            if row.project != project:
                raise RuntimeFailure("Container identity changed during inventory.")
            expected = ("ai-worker",) if project == SHADOW else ("db", "api", "worker", "prometheus", "grafana")
            if row.service not in expected or row.oneoff.lower() != "false":
                extra.append(row)
                continue
            if row.service in managed:
                raise RuntimeFailure(f"Ambiguous container for {project}/{row.service}.")
            managed[row.service] = row
    return managed, extra


def deployed_head(container, directory):
    # docker cp can read the immutable deployment's migration scripts while its writers are stopped.
    raw = docker("cp", f"{container.id}:/app/{directory}/versions/.", "-")
    revisions, parents = set(), set()
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".py") or Path(member.name).name == "__init__.py":
                continue
            if member.size > 256 * 1024:
                raise RuntimeFailure("Unexpected migration file size.")
            # Parse identifiers only. Never import or execute migration code.
            fields = {}
            for node in ast.parse(archive.extractfile(member).read()).body:
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for target in targets:
                        if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
                            fields[target.id] = ast.literal_eval(node.value)
            revision = fields["revision"]
            if revision in revisions:
                raise RuntimeFailure("Duplicate migration revision.")
            revisions.add(revision)
            parent = fields["down_revision"]
            if parent is not None:
                parents.update((parent,) if isinstance(parent, str) else parent)
    heads = revisions - parents
    if len(heads) != 1 or parents - revisions:
        raise RuntimeFailure("Unsupported deployment migration graph.")
    return heads.pop()


def db_query(db, sql):
    if db.volume != VOLUME:
        raise RuntimeFailure("Refusing an unexpected PostgreSQL volume.")
    try:
        data = docker("exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=3000 -c lock_timeout=500 -c timezone=UTC",
                      db.id, "sh", "-c", 'exec psql -XqAtw -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d statusmonitor -c "$1"',
                      "sh", sql)
    except RuntimeFailure as exc:
        raise RuntimeFailure("PostgreSQL read-only query failed; check the local socket, schema and timeout.") from exc
    return json.loads(data)


def schema_gate(rows, shadow=False):
    checks = (("ai-worker", "core", "alembic"), ("ai-worker", "shadow", "shadow/migrations")) if shadow else (
        ("api", "core", "alembic"), ("worker", "core", "alembic"))
    checked = set()
    for name, key, directory in checks:
        row = rows[name]
        if (row.image, directory) not in checked:
            schema = "shadow" if key == "shadow" else "public"
            versions = db_query(rows["db"], f"SELECT json_agg(version_num) FROM {schema}.alembic_version")
            if versions != [REVISIONS[key]] or deployed_head(row, directory) != REVISIONS[key]:
                raise RuntimeFailure(f"{name}: database or deployed {schema} migration head differs from {REVISIONS[key]}.")
            print(f"Schema: {name} image and database {schema}={REVISIONS[key]}.")
            checked.add((row.image, directory))


def wait_running(row):
    deadline = time.monotonic() + 90
    while True:
        state, health = docker("inspect", "--format",
            "{{.State.Status}}|" + HEALTH, row.id).decode().strip().split("|")
        if state == "running" and (health == "healthy" or (not health and row.service not in ("db", "api"))):
            return
        if state != "running" or health == "unhealthy" or time.monotonic() >= deadline:
            raise RuntimeFailure(f"{row.service} did not become ready ({state}/{health or 'no healthcheck'}).")
        time.sleep(2)


def collection(db):
    row = db_query(db, """WITH latest AS (
        SELECT id,checked_at FROM public.check_results WHERE monitor_id=9 AND config_revision=1
          AND source='automatic' ORDER BY id DESC LIMIT 1
    ), progress AS (
        SELECT last_check_id,failures,updated_at FROM shadow.progress WHERE monitor_id=9 AND config_revision=1
          AND model_key='fixed:v1' AND feature_version='http-checks-v1'
    ) SELECT json_build_object('id',(SELECT id FROM latest),'checked',(SELECT checked_at FROM latest),
       'age',(SELECT extract(epoch FROM now()-checked_at)::int FROM latest),
       'cursor',(SELECT last_check_id FROM progress),'failures',(SELECT failures FROM progress),
       'updated',(SELECT updated_at FROM progress),
       'prediction',(SELECT status FROM shadow.predictions WHERE monitor_id=9 AND config_revision=1
          AND model_key='fixed:v1' AND feature_version='http-checks-v1' AND anchor_id=(SELECT last_check_id FROM progress)))""")
    fresh = row["age"] is not None and 0 <= row["age"] <= 150
    status = "recent" if fresh else "stale/missing"
    print(f"HTTP collection (9/1 automatic): {status}; latest={row['id']} UTC={row['checked']}")
    caught = row["id"] is not None and row["cursor"] == row["id"] and row["failures"] == 0 and row["prediction"] is not None
    print(f"Shadow fixed:v1: cursor={row['cursor']} prediction={row['prediction']} failures={row['failures']} UTC={row['updated']}; "
          + ("caught up to latest check" if caught else "behind/missing/retrying"))
    return fresh and caught


def host_sample():
    path = Path(os.environ["LOCALAPPDATA"]) / "StatusMonitor/telemetry/history.db"
    if not local_file(path).is_file():
        raise RuntimeFailure("Host archive unavailable.")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        check(db)
        row = db.execute("SELECT event,observed,json_extract(payload,'$.quality') FROM signals "
                         "WHERE metric='cpu' ORDER BY event DESC LIMIT 1").fetchone()
    if not row:
        raise RuntimeFailure("Host archive contains no CPU samples.")
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(row[0])).total_seconds()
    fresh = 0 <= age <= 90 and row[2] == "ok"
    print(f"Host collection: {'recent' if fresh else 'stale/limited'}; CPU sample UTC={row[0]} saved UTC={row[1]}")
    return fresh


def manage(action):
    rows, extra = inventory()
    if action == "Status":
        for name in ORDER:
            r = rows.get(name)
            print(f"{name}: {r.state if r else 'absent'}; Docker health={r.health if r and r.health else 'not measured'}")
        for row in extra:
            if row.service == "migrate":
                print(f"migrate (deployment only): {row.state}")
        if not any(r.service == "migrate" for r in extra):
            print("migrate (deployment only): absent.")
        if "db" not in rows or rows["db"].state != "running":
            print("Database schema and collection: unavailable.")
            return False
        if "api" in rows and "worker" in rows:
            schema_gate(rows)
        if "ai-worker" in rows:
            schema_gate(rows, shadow=True)
        current = collection(rows["db"])
        return current and all(k in rows and rows[k].state == "running" and
                               (rows[k].health == "healthy" if k in ("db", "api")
                                else rows[k].health in ("", "healthy")) for k in ORDER)

    if "db" in rows and rows["db"].volume != VOLUME:
        raise RuntimeFailure("Unexpected PostgreSQL volume.")
    if any(r.state not in ("created","exited") for r in extra):
        raise RuntimeFailure("An unmanaged service is active in the deployment projects; review before changing state.")
    if any(r.state not in ("running", "created", "exited") for r in rows.values()):
        raise RuntimeFailure("A managed container is transitioning or requires operator attention.")
    if action == "StopCheck":
        return True
    if action == "Start":
        missing = set(ORDER) - rows.keys()
        if missing:
            raise RuntimeFailure("Existing container missing: " + ", ".join(sorted(missing)))
        for name in ORDER:
            if name == "ai-worker":
                schema_gate(rows, shadow=True)
            row = rows[name]
            if row.state != "running":
                docker("start", row.id, timeout=45)
                print(f"Started existing {name}.")
            wait_running(row)
            if name == "db":
                schema_gate(rows)
                active = db_query(row, "SELECT coalesce(json_agg(json_build_array(id,config_revision)), '[]') "
                                       "FROM public.monitors WHERE is_active")
                if active != [[9, 1]]:
                    raise RuntimeFailure("Active monitoring scope differs from the approved 9/1.")
    else:
        for name in reversed(ORDER):
            if name in rows and rows[name].state == "running":
                # Let PostgreSQL finish its own shutdown even if this CLI times out.
                docker("stop", "--time", "-1" if name == "db" else "35", rows[name].id, timeout=50)
                state = docker("inspect", "--format", "{{.State.Status}}", rows[name].id).decode().strip()
                if state != "exited":
                    raise RuntimeFailure(f"{name} did not stop; dependencies remain running.")
                print(f"Stopped {name}.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("Start", "Stop", "StopCheck", "Status", "HostSample"))
    action = parser.parse_args().action
    try:
        return 0 if (host_sample() if action == "HostSample" else manage(action)) else 1
    except RuntimeFailure as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, tarfile.TarError, SyntaxError):
        print("Runtime evidence unavailable or incompatible.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
