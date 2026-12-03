"""Start a finite real-clock study in a fresh Windows Docker Desktop project."""
import hashlib
import json
import os
import secrets
from uuid import uuid4

from scripts.ml_rehearsal import (
    ORIGINAL, ROOT, container_identity, inspect, mounted_volume, protected_directory, require, run,
)


def main():
    project = "sm-rt-" + uuid4().hex[:12]
    folder = protected_directory(project)
    print(f"Private run: %LOCALAPPDATA%/StatusMonitorBackups/{project}", flush=True)
    source_sha = run(["git", "rev-parse", "HEAD"], label="source revision")
    env = {**os.environ, "EXPERIMENT_PROJECT": project, "SOURCE_COMMIT": source_sha,
           "REHEARSAL_PASSWORD": secrets.token_hex(32), "EVIDENCE_DIR": str(folder)}
    compose = ["docker", "compose", "-p", project, "-f", "demo/realtime/compose.yaml"]

    def command(*args):
        return run(compose + list(args), label="isolated " + args[0], env=env, timeout=300)

    original = "statusmonitor-db-1"
    mounted_volume(original, "statusmonitor", ORIGINAL)
    production_id, _ = container_identity(original)
    volume = project + "_rehearsal_data"
    require(not command("ps", "-aq") and not run(
        ["docker", "volume", "ls", "-q", "--filter", "name=" + volume], label="fresh volume"),
        "Expected new isolated resources.")
    command("build", "capture")
    command("up", "-d", "--wait", "--wait-timeout", "90", "db")
    db = command("ps", "-q", "db")
    mounted_volume(db, project, volume)
    cluster, name = container_identity(db)
    require(cluster != production_id and name == "ml_rehearsal", "Cluster identity mismatch.")
    network = project + "_default"
    require(set(inspect(db, "NetworkSettings.Networks")) == {network}
            and run(["docker", "network", "inspect", "-f", "{{.Internal}}", network],
                    label="network isolation") == "true", "Expected isolated network.")
    tables = run(["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", db,
                  "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "ml_rehearsal", "-d", "ml_rehearsal",
                  "-c", "SELECT count(*) FROM pg_tables WHERE schemaname='public'"], label="empty cluster")
    require(tables == "0", "Refusing migration on a populated experiment database.")
    env["EXPERIMENT_CLUSTER"] = cluster
    command("run", "--rm", "--no-deps", "capture", "python", "-m", "alembic", "upgrade", "a02_incidents")
    paths = ("demo/incidents/realtime.py", "demo/incidents/fixture.py", "app/worker.py", "app/checker.py")
    manifest = dict(project=project, db_container=db, volume=volume, cluster=cluster, network=network,
                    image=run(["docker", "image", "inspect", "-f", "{{.Id}}", project+"-capture:local"],
                              label="capture image"), source_base=source_sha,
                    source_sha256={p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths})
    (folder/"run.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    command("up", "-d", "--no-deps", "capture")
    print("Capture launched. Read status.json for progress and verify container exit state.", flush=True)


if __name__ == "__main__":
    main()
