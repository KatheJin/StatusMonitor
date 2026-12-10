"""Private, local journal. Its unique ticket is also the at-most-once dispatch key."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time

from reporting.grounded import encoded

APP_ID = 0x534D4149
TTL = 120
LIMIT = 256


def private_root(path, create=False, *, allowed_files=frozenset({"runs.db", "runs.db-journal", "invoker.writer.lock"})):
    path = Path(path).absolute()
    if (path.resolve() != path or any((p/".git").exists() for p in (path, *path.parents))
            or any(p.is_symlink() or (os.name == "nt" and p.is_junction()) for p in (path,*path.parents))):
        raise ValueError("Choose a dedicated private directory outside Git.")
    if create:
        path.mkdir(mode=0o700)
    if not path.is_dir():
        raise ValueError("Initialize the private journal first.")
    if os.name == "nt":
        # Do not pass the caller's secrets to the ACL check.
        script = """
$ErrorActionPreference='Stop'
$p=$env:SM_JOURNAL_ROOT
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
if($env:SM_CREATE -eq '1'){
 $acl=[Security.AccessControl.DirectorySecurity]::new()
 $acl.SetAccessRuleProtection($true,$false)
 $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
 [IO.Directory]::SetAccessControl($p,$acl)
}
$d=[IO.Directory]::GetAccessControl($p)
if(!$d.AreAccessRulesProtected){exit 1}
foreach($acl in @($d)+@([IO.Directory]::GetFiles($p) | ForEach-Object {[IO.File]::GetAccessControl($_)})){
 $rules=$acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
 if($rules.Count -lt 1 -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value){exit 1}
 foreach($r in $rules){if($r.IdentityReference.Value -notin @($sid.Value,'S-1-5-18')){exit 1}}
}
"""
        shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        env = {k:os.environ[k] for k in ("SystemRoot","TEMP","TMP") if k in os.environ}
        subprocess.run([str(shell),"-NoProfile","-NonInteractive","-Command",script],
                       env={**env,"SM_JOURNAL_ROOT":str(path),"SM_CREATE":str(int(create))},
                       check=True, timeout=10, capture_output=True)
    elif path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError("Journal needs owner-only permissions.")
    for f in path.iterdir():
        if (f.name not in allowed_files or not f.is_file()
                or f.is_symlink() or f.stat().st_nlink != 1):
            raise ValueError("Unexpected journal file.")
    return path


class Changed(ValueError):
    """Another generation or a different local knowledge version now applies."""


class Journal:
    app_id = APP_ID

    def __init__(self, root, *, create=False, initialize_empty=False):
        self.root = private_root(root, create)
        self.path = self.root/"runs.db"
        if create or (initialize_empty and self.path.is_file() and self.path.stat().st_size == 0):
            with closing(sqlite3.connect(self.path)) as db:
                db.executescript(f"""
                    BEGIN IMMEDIATE;
                    PRAGMA application_id={self.app_id};
                    CREATE TABLE runs(ticket TEXT PRIMARY KEY, created REAL NOT NULL,
                      status TEXT NOT NULL, preview TEXT NOT NULL, started REAL, result TEXT);
                    COMMIT;
                """)
        with self.connect() as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != self.app_id:
                raise ValueError("Wrong journal.")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True,timeout=1)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            with db:
                yield db

    def approve(self, preview):
        return self.approve_once(preview)[0]

    def approve_once(self, preview):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM runs WHERE ticket=?",(preview["ticket"],)).fetchone()
            if not row:
                if db.execute("SELECT count(*) FROM runs").fetchone()[0] >= LIMIT:
                    raise ValueError("Journal full.")
                db.execute("INSERT INTO runs VALUES(?,?,'approved',?,NULL,NULL)",
                           (preview["ticket"],time.time(),encoded(preview).decode()))
        return self.get(preview["ticket"]), row is None

    def get(self, ticket):
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE ticket=?",(ticket,)).fetchone()
        if not row:
            raise LookupError("Unknown ticket.")
        item = dict(row)
        item["preview"] = json.loads(item["preview"])
        item["result"] = json.loads(item["result"]) if item["result"] else None
        return self.visible_state(item)

    @staticmethod
    def visible_state(item):
        now = time.time()
        if item["status"] == "approved" and now-item["created"] > TTL:
            item["status"] = "expired"
        if item["status"] == "in_flight" and now-item["started"] > 60:
            item["status"] = "uncertain"
        return item

    def recent(self):
        with self.connect() as db:
            rows = db.execute("""SELECT ticket,created,started,status,
                json_extract(preview,'$.selection') AS selection FROM runs
                ORDER BY created DESC LIMIT 30""").fetchall()
        return [dict(ticket=r["ticket"], status=self.visible_state(dict(r))["status"],
                     selection=json.loads(r["selection"])) for r in rows]

    def claim(self, ticket):
        with self.connect() as db:
            now = time.time()
            return db.execute("""UPDATE runs SET status='in_flight',started=?
                WHERE ticket=? AND status='approved' AND created BETWEEN ? AND ?""",
                (now,ticket,now-TTL,now)).rowcount == 1

    def finish(self, ticket, status, result):
        value = encoded(result)
        if len(value) > 1024*1024:
            raise ValueError("Result exceeds journal limit.")
        with self.connect() as db:
            if db.execute("UPDATE runs SET status=?,result=? WHERE ticket=? AND status='in_flight'",
                          (status,value.decode(),ticket)).rowcount != 1:
                raise RuntimeError("Lost journal claim.")
