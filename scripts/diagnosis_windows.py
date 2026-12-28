"""Original portable acceptance. Only the dedicated standard-user PR job may enter."""
from contextlib import closing
import ctypes
import os
from pathlib import Path
import re
from time import time
import traceback
from unittest.mock import patch

from demo.offline.client_fixture import minute
from desktop import monitor
from scripts import quality_preview
from scripts.history_native import (
    Desktop, check_tasks, extract, fingerprint, fresh_profile, owned, powershell, snapshot, verify_tree,
)


def guard():
    required = dict(GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted",
                    GITHUB_JOB="windows-diagnosis", GITHUB_REPOSITORY="KatheJin/StatusMonitor",
                    GITHUB_EVENT_NAME="pull_request", GITHUB_BASE_REF="main", RUNNER_ARCH="X64",
                    GITHUB_HEAD_REF="codex/026g-history-diagnosis-agent")
    if not (__debug__ and os.name == "nt" and all(os.environ.get(k)==v for k,v in required.items())
            and not ctypes.windll.shell32.IsUserAnAdmin()):
        raise RuntimeError("dedicated disposable job required")
    return fresh_profile()


class Review(Desktop):
    def act(self, action, label):
        self.check()
        assert Path(self.proc.exe()).samefile(self.app/"StatusMonitor.exe")
        print("DIAG UI", action, label if action != "capture" else "window", flush=True)
        result = powershell("-File","desktop/acceptance-window.ps1",str(self.child.pid),action,label)
        if result.returncode:
            line = re.search(rb"acceptance-window\.ps1:(\d+)", result.stderr)
            if line:
                print("DIAG UI source", int(line[1]), flush=True)
            raise RuntimeError("native action failed")

    def review(self, case, number):
        self.act("invoke","Report history")
        self.act("invoke","Full session")
        self.act("invoke","Analyze this selection")
        reply = "Gateway replies in those rounds " + ("11/11" if number == 1 else "10/11")
        missing = "No reply 0 · Unknown " + str(number-1)
        self.act("wait",reply)
        self.act("wait",missing)
        self.act("focus","Inspect interval")
        photo = case/("answer-" + str(number) + ".png")
        assert not photo.exists()
        self.act("capture",str(photo))
        assert photo.stat().st_size > 8192
        print("DIAG WINDOW",number,fingerprint(photo),flush=True)
        if number == 1:
            # Invoke adjacent buttons on this exact WebView, without changing product timing.
            result = powershell("-File","desktop/diagnosis-cancel.ps1",str(self.child.pid))
            assert result.returncode == 0
            self.act("wait","Analysis stopped and cleared.")
            self.act("invoke","Analyze this selection")
            self.act("wait",reply)
            print("DIAG stop, clear, retry and recheck passed",flush=True)
        self.act("invoke","Inspect interval")
        self.act("wait","Check selected evidence")
        self.act("invoke","Check selected evidence")
        self.act("wait","Review incidents · Partial list")
        self.act("wait","Full session")
        self.act("invoke","Full session")
        self.act("invoke","Analyze this selection")
        self.act("wait",reply)
        self.act("wait","58/60" if number == 1 else "57/60")
        print("DIAG interval and full session",number,flush=True)


def main():
    case, home = guard()
    check_tasks()
    app, manifest = extract(case)
    assert not (app/"application/demo").exists()
    assert not (app/"application/reporting/agent/responses_fixture.py").exists()
    assert not list((app/"runtime/site").glob("openai*"))
    desktop = Review(app,home)
    path = home/"Monitoring/series.db"
    report = home/"History/network.db"
    with desktop.opened():
        owned(home,path,report)
    shares = snapshot(report,reports=True)
    origin = int(time()//60)*60-360
    for number in (1,2):
        def pattern(role, slot):
            if number == 2 and (role,slot) == ("gateway",16):
                return None
            return minute(role,slot)
        with closing(monitor.connect(path)) as db, patch.dict(quality_preview.SPEC, synthetic=True):
            quality_preview.seed(db,path,origin+120*(number-1),60,pattern,number)
        before = snapshot(path)
        with desktop.opened():
            desktop.review(case,number)
        assert snapshot(path) == before and snapshot(report,reports=True) == shares
        print("DIAG recordings and shares unchanged",number,flush=True)
    verify_tree(app,manifest)
    check_tasks()
    print("DIAG FINAL original package intact, no tasks or active holders",flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        frames = [(Path(f.filename).stem, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).name in ("diagnosis_windows.py","history_native.py","quality_preview.py")]
        print("DIAG FAILED",type(exc).__name__,frames,flush=True)
        raise SystemExit(1) from None
