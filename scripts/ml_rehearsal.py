"""Windows Docker Desktop. Run python -m scripts.ml_rehearsal from the repository root."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from time import monotonic
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from ml import profile, profile_db as sql
from ml.replay import summarize

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = "statusmonitor_postgres_data"
FIXTURE_DB = "ml_rehearsal"
FIELDS = {
    "monitors": "id,name,url,is_active,created_at",
    "check_results": "id,monitor_id,status_code,is_up,response_time_ms,error,checked_at",
}
IDENTITY = "SELECT system_identifier::text AS cluster,current_database() AS db FROM pg_control_system()"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(args, *, label, env=None, stdin=None, stdout=subprocess.PIPE, timeout=120):
    result = subprocess.run(args, cwd=ROOT, env=env, stdin=stdin, stdout=stdout,
                            stderr=subprocess.PIPE, timeout=timeout)
    # Docker, SQL and Python diagnostics can contain original record values or secrets.
    require(result.returncode == 0, f"{label} failed (exit {result.returncode}).")
    return result.stdout.decode("utf-8").strip() if stdout == subprocess.PIPE else None


def inspect(container, field):
    return json.loads(run(["docker", "inspect", "--format", "{{json ." + field + "}}", container],
                          label="container identity"))


def mounted_volume(container, project, volume):
    labels = inspect(container, "Config.Labels")
    mounts = inspect(container, "Mounts")
    require(labels.get("com.docker.compose.project") == project
            and labels.get("com.docker.compose.service") == "db", "Unexpected container owner.")
    require(len(mounts) == 1 and mounts[0]["Type"] == "volume" and mounts[0]["Name"] == volume
            and mounts[0]["Destination"] == "/var/lib/postgresql/data", "Unexpected data mount.")
    return volume


def container_identity(container):
    cmd = 'exec psql -XAtq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"'
    return run(["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on",
                container, "sh", "-ec", cmd, "identity", IDENTITY], label="read cluster identity").split("|")


def protected_directory(token):
    # Apply and verify the ACL before opening the archive. The parent contains no data files.
    folder = Path(os.environ["LOCALAPPDATA"]) / "StatusMonitorBackups" / token
    require(not folder.resolve().is_relative_to(ROOT) and not folder.exists(), "Unsafe backup destination.")
    script = """
$ErrorActionPreference = 'Stop'
$p = $env:REHEARSAL_BACKUP
New-Item -ItemType Directory -Path $p -ErrorAction Stop | Out-Null
$d = Get-Item -LiteralPath $p
while ($d) {
    if ($d.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point in backup path' }
    $d = $d.Parent
}
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = New-Object Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true, $false)
$rule = [Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl',
    'ContainerInherit,ObjectInherit', 'None', 'Allow')
$acl.AddAccessRule($rule)
[IO.Directory]::SetAccessControl($p, $acl)
$actual = [IO.Directory]::GetAccessControl($p)
$rules = @($actual.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
if (!$actual.AreAccessRulesProtected -or $rules.Count -ne 1 -or
    $rules[0].IdentityReference.Value -ne $sid.Value -or $rules[0].AccessControlType -ne 'Allow') {
    throw 'Backup ACL mismatch'
}
"""
    run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], label="protect archive directory",
        env={**os.environ, "REHEARSAL_BACKUP": str(folder)})
    return folder


def digests(db, limits=None):
    """Binary COPY includes PostgreSQL's null and length framing. Never materialize or print raw rows."""
    result = {}
    for table, columns in FIELDS.items():
        # Both identifiers are fixed constants. Cutoff comes from the original int4 primary key.
        condition = "" if limits is None else f" WHERE id <= {int(limits[table]['max_id'])}"
        base = f" FROM public.{table}{condition}"
        counts = db.execute("SELECT count(*) AS n, coalesce(max(id),0) AS max_id" + base).fetchone()
        digest = hashlib.sha256()
        with db.cursor() as cur, cur.copy(f"COPY (SELECT {columns}{base} ORDER BY id) TO STDOUT (FORMAT binary)") as cp:
            for chunk in cp:
                digest.update(chunk)
        result[table] = {**counts, "sha256": digest.hexdigest()}
    return result


def inventory(db, version):
    report = profile.assess(connect=lambda: nullcontext(db))
    sections = report["sections"]
    require("diagnostic" not in report and not report["incomplete_sections"]
            and sections["schema"]["revision"] == version, "Incomplete physical schema assessment.")
    mode = "formal" if version == sql.CURRENT else "legacy_diagnostic"
    replay = summarize(sql.stream(db, sql.Queries(version).checks()), mode)
    ready = sections["readiness"]
    expected = ready["formal_windows"] if mode == "formal" else ready["temporal_windows"]
    require(replay["covered"] == expected and replay["anchors"] == sections["history"]["checks"],
            "Profiler and feature replay disagree.")
    return dict(checks=replay["anchors"], raw=ready["temporal_windows"], formal=replay["formal_covered"],
                statuses=replay["status_counts"], up=sections["history"]["up"], down=sections["history"]["down"])


def source_state(db):
    versions, columns = sql.schema(db)
    require(sql.known_revision(versions) == sql.OLD, "Expected the known legacy source.")
    sql.validate_schema(sql.OLD, columns)
    for table, fields in FIELDS.items():
        require(set(columns[table]) == set(fields.split(",")), "Unaccounted original table columns.")
    require(db.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on",
            "Read-only source transaction required.")
    # Include actual constraints, indexes and defaults in the source schema comparison.
    cur = db.execute("""SELECT c.relname AS tbl, a.attname AS col, a.atttypid::regtype::text AS typ,
        a.attnotnull, pg_get_expr(d.adbin,d.adrelid) AS def FROM pg_class c
        JOIN pg_namespace s ON s.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid
        LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
        WHERE s.nspname='public' AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
        ORDER BY c.relname,a.attnum""")
    schema = list(cur)
    schema += list(db.execute("SELECT indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY indexname"))
    schema += list(db.execute("""SELECT conrelid::regclass::text,conname,pg_get_constraintdef(oid)
        FROM pg_constraint WHERE connamespace='public'::regnamespace ORDER BY conrelid::regclass::text,conname"""))
    return dict(original=digests(db), inventory=inventory(db, sql.OLD),
                schema_sha256=hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest())


def child(env, args, label, timeout=120):
    return run([sys.executable, "-B", *args], env=env, label=label, timeout=timeout)


def save_archive(path, source, snapshot_id):
    dump = 'exec pg_dump -Fc --lock-wait-timeout=5s --snapshot="$1" -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    partial = path.with_suffix(".dump.partial")
    with partial.open("xb") as output:
        run(["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", source,
             "sh", "-ec", dump, "dump", snapshot_id], label="source snapshot backup", stdout=output)
    partial.rename(path)


def check_fixture(env, connect, baseline, manifest):
    result = child(env, ["-m", "scripts.ml_rehearsal_fixture"], "physical constraint and worker verification", 780)
    manifest["fixture"] = json.loads(result)
    with connect() as db:
        require(digests(db, baseline["original"]) == baseline["original"], "Fixture altered original rows.")
        manifest["after_fixture"] = inventory(db, sql.CURRENT)
    acceptance = child(env, ["-m", "pytest", "-q", "-p", "no:cacheprovider", "scripts/verify_ml_replay.py"],
                       "physical PostgreSQL replay acceptance")
    require("2 passed" in acceptance, "Both replay checks must pass.")
    prof = json.loads(child(env, ["-m", "ml.profile", "--json"], "physical profiler CLI"))
    rep = json.loads(child(env, ["-m", "ml.replay"], "physical replay CLI"))
    require(prof["status"] == "candidates_available" and not prof["incomplete_sections"]
            and rep["status"] == "completed" and rep["scope"] == "formal"
            and rep["formal_covered"] == prof["sections"]["readiness"]["formal_windows"]
            == manifest["fixture"]["formal_windows"], "CLI formal window mismatch.")
    manifest["postgres_tests"] = 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migration-only", action="store_true",
                        help="stop after checking the upgraded clone, before adding fixture data")
    args = parser.parse_args()
    require(Path.cwd().resolve() == ROOT and os.name == "nt", "Run from the project root on Windows.")
    token = uuid4().hex[:12]
    project = "sm-ml-" + token
    folder = protected_directory(token)
    archive = folder / "source.dump"
    print(f"Private backup directory: %LOCALAPPDATA%/StatusMonitorBackups/{token}", flush=True)
    source_compose = ["docker", "compose", "-p", "statusmonitor", "-f", "compose.yaml"]
    require(run(source_compose + ["ps", "--services", "--status", "running"], label="source services") == "db",
            "Source writers must be quiescent.")
    source = run(source_compose + ["ps", "-q", "db"], label="source container")
    mounted_volume(source, "statusmonitor", ORIGINAL)
    source_identity = container_identity(source)
    env = {**os.environ, "REHEARSAL_PASSWORD": secrets.token_hex(32)}
    compose = ["docker", "compose", "-p", project, "-f", "demo/ml-rehearsal/compose.yaml"]
    clone_volume = project + "_rehearsal_data"
    require(not run(["docker", "volume", "ls", "-q", "--filter", "name=" + clone_volume], label="fresh volume")
            and not run(compose + ["ps", "-aq"], label="fresh project", env=env), "Existing clone resources.")
    with sql.snapshot() as db:
        identity = db.execute(IDENTITY).fetchone()
        require(identity["db"] == "statusmonitor" and [identity["cluster"], identity["db"]] == source_identity,
                "Source connection mismatch.")
        writers = db.execute("""SELECT count(*) AS n FROM pg_stat_activity WHERE datname=current_database()
            AND pid<>pg_backend_pid() AND backend_type='client backend'""").fetchone()["n"]
        require(writers == 0, "Other source clients found.")
        baseline = source_state(db)
        snap = db.execute("SELECT pg_export_snapshot() AS id, now()::text AS at").fetchone()
        save_archive(archive, source, snap["id"])
    with archive.open("rb") as f:
        archive_hash = hashlib.file_digest(f, "sha256").hexdigest()
    manifest = dict(status="incomplete", mode="migration_only" if args.migration_only else "full",
                    project=project, source_volume=ORIGINAL, clone_volume=clone_volume, source_id=source[:12],
                    source_cluster=identity["cluster"], snapshot_utc=snap["at"], baseline=baseline,
                    archive_bytes=archive.stat().st_size, archive_sha256=archive_hash)
    evidence = folder / "evidence.json"
    evidence.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Saved binary backup and original checksums.", flush=True)
    clone = None
    try:
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "90", "db"], label="start isolated database", env=env)
        candidate = run(compose + ["ps", "-q", "db"], env=env, label="clone container")
        require(candidate and candidate != source, "Clone container must be distinct.")
        mounted_volume(candidate, project, clone_volume)
        clone = candidate
        require(inspect(source, "Image") == inspect(clone, "Image"), "PostgreSQL images differ.")
        cluster, name = container_identity(clone)
        require(cluster != identity["cluster"] and name == FIXTURE_DB, "Unsafe clone identity.")
        ports = inspect(clone, "NetworkSettings.Ports")["5432/tcp"]
        require(len(ports) == 1 and ports[0]["HostIp"] == "127.0.0.1", "Clone must bind only to loopback.")
        port = ports[0]["HostPort"]
        env.update(POSTGRES_HOST="127.0.0.1", POSTGRES_PORT=port, POSTGRES_USER=FIXTURE_DB,
                   POSTGRES_DB=FIXTURE_DB, POSTGRES_PASSWORD=env["REHEARSAL_PASSWORD"], REHEARSAL_CLUSTER=cluster)
        manifest.update(clone_id=clone[:12], clone_cluster=cluster, clone_port=port)

        def connect():
            db = psycopg.connect(host="127.0.0.1", port=port, user=FIXTURE_DB, dbname=FIXTURE_DB,
                                   password=env["REHEARSAL_PASSWORD"], row_factory=dict_row, connect_timeout=4,
                                   options="-c default_transaction_read_only=on -c timezone=UTC -c statement_timeout=10000")
            db.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            return db

        with connect() as db:
            require(db.execute(IDENTITY).fetchone() == {"cluster": cluster, "db": name},
                    "Port does not lead to the verified clone.")
            require(not db.execute("SELECT 1 FROM pg_tables WHERE schemaname='public'").fetchone(),
                    "Restore requires an empty database.")
        with archive.open("rb") as f:
            toc = run(["docker", "exec", "-i", clone, "pg_restore", "--list"], label="archive catalog", stdin=f)
            for tbl in ("alembic_version", *FIELDS):
                require(f"TABLE DATA public {tbl} " in toc, "Archive missing expected table data.")
        start = monotonic()
        with archive.open("rb") as f:
            run(["docker", "exec", "-i", clone, "pg_restore", "--exit-on-error", "--single-transaction",
                 "--no-owner", "-U", FIXTURE_DB, "-d", name], label="restore to clone", stdin=f)
        manifest["restore_seconds"] = round(monotonic()-start, 3)
        with connect() as db:
            require(source_state(db) == baseline, "Restored legacy snapshot does not match source.")
        print("Restored baseline verified. Applying pinned migration on clone.", flush=True)
        start = monotonic()
        child(env, ["-m", "alembic", "upgrade", sql.CURRENT], "isolated Alembic upgrade")
        manifest["upgrade_seconds"] = round(monotonic()-start, 3)
        child(env, ["-m", "alembic", "check"], "physical metadata comparison")
        with connect() as db:
            require(digests(db) == baseline["original"], "Original fields changed during migration.")
            migrated = inventory(db, sql.CURRENT)
            n = migrated["checks"]
            require(migrated["formal"] == 0 and migrated["raw"] == baseline["inventory"]["raw"]
                    and migrated["statuses"].get("ineligible", 0) == n, "Incorrect migrated eligibility.")
            require(not db.execute("SELECT 1 FROM monitors WHERE config_revision IS DISTINCT FROM 1").fetchone()
                    and not db.execute("""SELECT 1 FROM check_results WHERE source IS DISTINCT FROM 'legacy'
                        OR config_revision IS DISTINCT FROM 0 OR check_url IS NOT NULL""").fetchone(),
                    "Incorrect legacy provenance.")
            manifest["after_upgrade"] = migrated
        if not args.migration_only:
            print("Original fields verified. Collecting local-only worker checks.", flush=True)
            check_fixture(env, connect, baseline, manifest)
    finally:
        try:
            if clone:
                run(["docker", "stop", clone], label="stop verified clone")
        finally:
            mounted_volume(source, "statusmonitor", ORIGINAL)
            require(container_identity(source) == source_identity, "Source identity changed.")
            with sql.snapshot() as db:
                require(db.execute(IDENTITY).fetchone() == identity and source_state(db) == baseline,
                        "Final original database check differs.")
            with archive.open("rb") as f:
                require(hashlib.file_digest(f, "sha256").hexdigest() == archive_hash, "Backup checksum changed.")
            manifest["source_rechecked"] = True
    manifest["status"] = "completed"
    evidence.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("PASS: backup restored, clone upgraded, original database rechecked. Evidence saved privately.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        print(f"STOP: {type(exc).__name__}", file=sys.stderr)
        sys.exit(2)
