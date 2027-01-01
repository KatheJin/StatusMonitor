"""Exercise actual setup and MSI transactions only inside a disposable hosted Windows runner."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
import winreg
from zipfile import ZipFile


def run():
    if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Disposable GitHub-hosted Windows runner required")
    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    temp = Path(os.environ["RUNNER_TEMP"])
    from verify import inspect_payload, verify
    verify(temp / "distribution", subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
    exe = temp / "distribution/StatusMonitor-Setup-x64.exe"
    old = temp / "msi-fixtures/old.exe"
    broken = temp / "msi-fixtures/interrupted.exe"
    dest = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Installed 日本語 桌面"
    desktop = Path(os.environ["LOCALAPPDATA"]) / "StatusMonitor Desktop Alpha"
    hist = desktop / "History/network.db"
    ai = desktop / "AI/runs.db"
    backup = temp / "history.smbackup"
    evidence = temp / "evidence"
    results = []
    arp = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StatusMonitorDesktop"
    def registered():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, arp) as key:
                return winreg.QueryValueEx(key, "DisplayVersion")[0]
        except FileNotFoundError:
            return None
    def sql(path, statement, args=()):
        db = sqlite3.connect(path, timeout=3)
        try:
            with db:
                return db.execute(statement, args).fetchall()
        finally:
            db.close()
    def record(name):
        results.append(name)
        (evidence / "installation.json").write_text(json.dumps(results, indent=2))
        print("INSTALLATION PASS " + name, flush=True)
    def batch(image, *args, expected=0):
        result = subprocess.run([image, "--batch", *args], capture_output=True, text=True, timeout=180)
        if result.returncode != expected:
            raise AssertionError(f"{image.name} {args[0]} returned {result.returncode} {result.stderr[-300:]}")
    def ui(child, action, text):
        subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-File", "desktop/acceptance-window.ps1",
                        str(child.pid), action, str(text)], check=True, timeout=115)
    def close(child):
        subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                        f"if (!(Get-Process -Id {child.pid}).CloseMainWindow()) {{exit 1}}"], check=True)
        assert child.wait(timeout=20) == 0
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    from ctypes import windll
    buf = ctypes.create_unicode_buffer(260)
    def shell_folder(csidl):
        assert windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0
        return Path(buf.value)
    start = shell_folder(2) / "Status Monitor.lnk"
    shortcut = shell_folder(16) / "Status Monitor.lnk"
    assert not dest.exists() and registered() is None and not backup.exists()
    assert hist.is_file() and ai.is_file() and not start.exists() and not shortcut.exists()
    previous = sql(hist, "SELECT id FROM runs ORDER BY id")
    assert previous and not sql(ai, "SELECT ticket FROM runs")
    sibling = temp / "coexist-8770/network.db"
    boundary = digest(sibling)
    # The built-in Guests group is resolvable on the runner. Grant only on this empty test folder.
    shared_folder = dest.with_name("StatusMonitor RC shared test")
    shared_folder.mkdir(parents=True, exist_ok=False)
    subprocess.run(["icacls", shared_folder, "/grant", "*S-1-5-32-546:(OI)(CI)M"],
                   check=True, stdout=subprocess.DEVNULL)
    batch(exe, "install", shared_folder, "start", expected=31)
    assert not any(shared_folder.iterdir()) and registered() is None
    shared_folder.rmdir()
    record("Setup rejects writable-by-others program folders before registration")
    popup = subprocess.Popen([exe])
    try:
        ui(popup, "wait", "Next")
        for locale in ("zh-CN", "ja-JP", "en-US"):
            ui(popup, "setup-language", locale)
        record("Setup language selector changed the next action in Chinese, Japanese and English")
        ui(popup, "capture", evidence / "desktop-installer.png")
        ui(popup, "invoke", "Next")
        ui(popup, "wait", "Install")
        ui(popup, "setup-folder", r"C:\Apps\StatusMonitor")
        ui(popup, "capture", evidence / "desktop-installer-location.png")
        ui(popup, "invoke", "Back")
        ui(popup, "wait", "Next")
        assert registered() is None
        record("Native setup review and back navigation before installation")
    finally:
        close(popup)
    previous_setup = temp / "previous-release/StatusMonitor-Setup-x64.exe"
    if previous_setup.exists():
        assert digest(previous_setup) == "c5e972bff9ca3b5671079e19ca9a50939747b31f838bab05bd82cb087d4e6a83"
        old = previous_setup
        record("Verified original 0.3.6 setup from PR #62")
    else:
        record("Using the generated 0.3.6 upgrade fixture")
    batch(old, "install", dest, "desktop")
    assert registered() == "0.3.6" and start.is_file() and shortcut.is_file()
    assert sql(hist, "SELECT id FROM runs ORDER BY id") == previous
    record("Per-user first install, start/desktop shortcuts and portable history continuity")

    app = dest / "StatusMonitor.exe"
    child = subprocess.Popen([app])
    try:
        ui(child, "wait", "Open report")
        batch(exe, "install", dest, "desktop", expected=23)
        ui(child, "invoke", "Choose a test")
        ui(child, "invoke", "Start test")
        ui(child, "wait", "Review guidance")
    finally:
        close(child)
    assert len(sql(hist, "SELECT id FROM runs WHERE profile='lab' AND state='completed'")) >= 2
    record("Installed window completed a loopback run and blocked a simultaneous upgrade")
    # These samples came from the portable loopback test in this disposable profile.
    # Logical backup omits the series, so compare the original records across maintenance.
    series = desktop / "Monitoring/series.db"
    def retained_series():
        return (sql(series, "SELECT * FROM sessions ORDER BY id"),
                sql(series, "SELECT * FROM points ORDER BY seq"))
    prior_series = retained_series()
    assert prior_series[0] and len(prior_series[1]) >= 2
    batch(exe, "backup", backup)
    saved = json.loads(backup.read_bytes())
    assert saved["accounting"] and set(saved) == {"format","language","runs","accounting","content_sha256"}
    sentinel = "d" * 64
    sql(ai, "INSERT INTO runs VALUES(?,1,'uncertain','{}',1,NULL)", (sentinel,))
    before_ai = sql(ai, "SELECT * FROM runs")
    # Exercise the very same free-space guard with the actual volume and an impossible requirement.
    pressure = subprocess.run([broken, "--check-space", dest], capture_output=True, timeout=30)
    assert pressure.returncode == 20, f"Expected the space guard, received {pressure.returncode}"
    sql(hist, "PRAGMA user_version=99")
    try:
        batch(exe, "install", dest, "desktop", expected=21)
        assert registered() == "0.3.6"
    finally:
        sql(hist, "PRAGMA user_version=1")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes=(wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE)
    api.CreateFileW.restype=wintypes.HANDLE
    api.CloseHandle.argtypes=(wintypes.HANDLE,)
    lock = api.CreateFileW(str(dest/"application/desktop/features.py"), 0x80000000, 0, None, 3, 0, None)
    assert lock != wintypes.HANDLE(-1).value
    try:
        batch(exe, "install", dest, "desktop", expected=24)
    finally:
        api.CloseHandle(lock)
    record("Insufficient space, incompatible schema and in-use file rejected before upgrade")
    pair = sql(hist, "SELECT id FROM runs WHERE state='completed' ORDER BY epoch LIMIT 2")
    assert len(pair) == 2
    for row in pair:
        sql(hist, "INSERT INTO desktop_shares VALUES(?)", row)
    client = subprocess.Popen([dest / "runtime/python.exe", "-I", "-B",
                               str(Path("desktop/acceptance-mcp.py").resolve()), "--predecessor"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert client.stdout.readline().strip() == "SHARED"
        batch(exe, "install", dest, "desktop", expected=23)
        sql(hist, "DELETE FROM desktop_shares")
        reply, _ = client.communicate("revoked\n", timeout=30)
        assert reply.strip() == "REVOKED" and client.returncode == 0
    finally:
        if client.poll() is None:
            client.terminate()
            client.wait(timeout=10)
    record("Connected read-only MCP session blocks changes and releases guard on disconnect")

    prior = digest(dest / "StatusMonitorMaintenance.exe")
    original = dest
    relocated = dest.with_name("Relocated Status Monitor")
    assert not relocated.exists()
    change = subprocess.Popen([exe])
    try:
        ui(change, "invoke", "Next")
        ui(change, "setup-folder", r"C:\Apps\StatusMonitor")
        ui(change, "invoke", "Upgrade")
        ui(change, "wait", "Move to another folder")
        ui(change, "wait", "Open uninstall options…")
        ui(change, "invoke", "Return to location")
        ui(change, "wait", "Upgrade")
    finally:
        close(change)
    batch(exe, "install", relocated, "desktop", expected=32)
    assert not relocated.exists() and registered() == "0.3.6" and digest(dest / "StatusMonitorMaintenance.exe") == prior
    record("Selecting another folder preserves the existing installation before showing move instructions")
    batch(broken, "install", original, "desktop", expected=40)
    raw = (temp / "rollback.log").read_bytes()
    log = raw.decode("utf-16" if raw.startswith(b"\xff\xfe") else "mbcs", errors="replace")
    assert "TestInterrupt" in log and "Rollback" in log and "InstallFiles" in log, "Expected deferred rollback evidence"
    assert registered() == "0.3.6" and digest(dest / "StatusMonitorMaintenance.exe") == prior and start.exists()
    assert sql(ai, "SELECT * FROM runs") == before_ai
    assert retained_series() == prior_series
    record("Deferred MSI failure rolled back the old product, files and registration")
    batch(exe, "uninstall", "keep")
    assert registered() is None and not (original / "StatusMonitor.exe").exists()
    assert not start.exists() and not shortcut.exists() and sql(ai, "SELECT * FROM runs") == before_ai
    batch(exe, "install", relocated, "desktop")
    dest = relocated
    app = dest / "StatusMonitor.exe"
    assert not (original / "StatusMonitor.exe").exists() and app.is_file()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, arp) as key:
        assert Path(winreg.QueryValueEx(key,"InstallLocation")[0]) == dest
    record("Keep-data move from genuine predecessor to a clean destination with new registration")
    assert registered() == version and digest(dest / "StatusMonitorMaintenance.exe") != prior
    record("New installation has the candidate maintenance executable")
    # The first activity-guard check used the predecessor. Now exercise the installed RC.
    sql(hist, "DELETE FROM desktop_shares")
    pair = sql(hist, "SELECT id FROM runs WHERE state='completed' ORDER BY epoch LIMIT 2")
    assert len(pair) == 2
    for row in pair:
        sql(hist, "INSERT INTO desktop_shares VALUES(?)", row)
    interpreter = dest / "runtime/python.exe"
    checked = subprocess.run([interpreter, "-I", "-B", "-m", "desktop.mcp", "--check"],
                             capture_output=True, timeout=30)
    assert checked.returncode == 0 and not checked.stdout and b"preflight_ok" in checked.stderr
    client = subprocess.Popen([interpreter, "-I", "-B", str(Path("desktop/acceptance-mcp.py").resolve())],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert client.stdout.readline().strip() == "SHARED"
        batch(exe, "uninstall", "keep", expected=23)
        sql(hist, "DELETE FROM desktop_shares")
        reply, _ = client.communicate("revoked\n", timeout=30)
        assert reply.strip() == "REVOKED" and client.returncode == 0
    finally:
        if client.poll() is None:
            client.kill()
            client.wait(timeout=10)
    record("Installed RC MCP preflight, raw initialize, frame limit, SDK comparison, denial and live revocation")
    batch(old, "install", dest, "desktop", expected=25)
    expected = digest(dest / "README.md")
    (dest / "README.md").write_text("disposable damaged file")
    batch(exe, "install", dest, "desktop")
    assert digest(dest / "README.md") == expected
    assert shortcut.is_file() and sql(ai, "SELECT * FROM runs") == before_ai
    record("Downgrade rejection and internal same-version file repair")
    child = subprocess.Popen([app])
    try:
        ui(child, "wait", "One-time test history")
    finally:
        close(child)

    key = saved["runs"][0][0]
    sql(hist, "DELETE FROM runs WHERE id=?", (key,))
    sql(hist, "INSERT OR REPLACE INTO desktop_shares VALUES(?)", (saved["runs"][-1][0],))
    alternate = temp / "invalid.smbackup"
    alternate.write_text('{"format":"unknown"}')
    batch(exe, "restore", alternate, expected=28)
    assert sql(hist, "SELECT id FROM desktop_shares")
    batch(exe, "restore", backup)
    assert sql(hist, "SELECT id FROM runs WHERE id=?", (key,)) == [(key,)]
    assert not sql(hist, "SELECT * FROM desktop_shares")
    assert sql(hist, "SELECT id FROM desktop_restored WHERE id=?", (key,)) == [(key,)]
    assert sql(hist, "SELECT count(*) FROM desktop_accounting")[0][0] == len(saved["accounting"])
    assert sql(ai, "SELECT * FROM runs") == before_ai
    batch(exe, "uninstall", "delete-confirmed", expected=28)
    assert registered() == version
    assert retained_series() == prior_series
    record("Logical backup and atomic restore, revoked grants, inert accounting, retained uncertain dispatch")
    subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-File",
                    "desktop/installer/maintenance-ui.ps1", str(dest)], check=True, timeout=150)
    remnants = {"registration": registered(), "program": app.exists(), "start": start.exists(), "desktop": shortcut.exists()}
    assert not any(remnants.values()), f"Keep-data uninstall remnants: {remnants}"
    record("Windows Installed apps command removed the custom-location program, registration and shortcuts")
    assert sql(ai, "SELECT * FROM runs") == before_ai and backup.is_file()
    # The final in-place upgrade must use the actual published installer. The older
    # fixture above is still exercised for failed transactions and keep-data moves.
    public = temp / "public-beta/StatusMonitor-Setup-x64.exe"
    assert digest(public) == "bd888a37db66758f1a87d5dde69b8a7b7ef9fee21854eed5dfb639f725d59552"
    batch(public, "install", dest, "desktop")
    assert registered() == "0.4.2" and shortcut.is_file()
    assert retained_series() == prior_series
    record("Installed verified public 0.4.2 beta 2 with the original monitoring rows")
    batch(exe, "install", dest, "start")
    assert registered() == version and start.exists() and not shortcut.exists()
    with ZipFile(temp / "distribution/StatusMonitor-Portable-x64.zip") as portable:
        manifest = portable.read("StatusMonitor/SHA256SUMS.txt").decode("utf-8")
        inspect_payload("StatusMonitorMaintenance.exe", (dest / "StatusMonitorMaintenance.exe").read_bytes())
        assert (dest / "SHA256SUMS.txt").read_bytes() == manifest.encode("utf-8")
        expected_files = {"SHA256SUMS.txt", "StatusMonitorMaintenance.exe"}
        for line in manifest.splitlines():
            value, filename = line.split("  ", 1)
            assert digest(dest / filename) == value, f"Upgraded payload differs: {filename}"
            expected_files.add(filename)
        actual_files = {item.relative_to(dest).as_posix() for item in dest.rglob("*") if item.is_file()}
        assert actual_files == expected_files, f"Installed inventory difference: {actual_files ^ expected_files}"
    assert retained_series() == prior_series
    record("Monitoring rows survived rollback, keep-data relocation, logical restore and upgrade unchanged")
    record("In-place major upgrade retained its directory, shortcut choice and exact new payload")
    # Only this synthetic unresolved row can be cleared in the disposable fixture.
    assert sql(ai, "SELECT ticket,status FROM runs") == [(sentinel,"uncertain")]
    sql(ai, "DELETE FROM runs WHERE ticket=? AND status='uncertain'", (sentinel,))
    # Only this disposable profile. Even a single unrelated entry must block deletion.
    assistant = desktop / "Assistant"
    (assistant / "Empty").mkdir(parents=True, exist_ok=True)
    (assistant / "registration").write_bytes(b"")
    checks = desktop / "BackgroundChecks"
    checks.mkdir()
    (checks / "series.db").write_bytes(series.read_bytes())
    unexpected = assistant / "Empty/unknown.txt"
    unexpected.write_bytes(b"preserve")
    batch(exe, "uninstall", "delete-confirmed", expected=27)
    assert unexpected.read_bytes() == b"preserve" and registered() == version
    unexpected.unlink()
    record("Unknown assistant content prevented removal of the temporary profile")
    batch(exe, "uninstall", "delete-confirmed")
    assert not desktop.exists(), "Private desktop root survived explicit removal"
    assert not dest.exists(), "Installed program directory survived removal"
    assert registered() is None and not start.exists() and not shortcut.exists()
    assert backup.is_file() and digest(sibling) == boundary
    record("Keep-data uninstall, reinstall, explicit private-data removal and 8770 isolation")
    # Exercise an explicitly selected folder outside the account profile on this disposable runner.
    from uuid import uuid4

    def verify_launch(folder, launch):
        args = [] if launch else ["-ExpectClosed"]
        subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-File",
                        "desktop/installer/verify-launch.ps1", str(folder), *args], check=True, timeout=160)

    def fresh_install(launch):
        dest = Path(os.environ["SystemDrive"] + "/") / ("StatusMonitor-" + uuid4().hex)
        assert not dest.exists()
        wizard = subprocess.Popen([exe])
        try:
            ui(wizard, "invoke", "Next")
            ui(wizard, "wait", "Install")
            ui(wizard, "setup-folder", str(dest))
            ui(wizard, "invoke", "Install")
            if launch:
                ui(wizard, "capture", evidence / "desktop-installer-progress.png")
            ui(wizard, "wait", "Installation complete")
            if launch:
                ui(wizard, "capture", evidence / "desktop-installer-complete.png")
                ui(wizard, "invoke", "Open Status Monitor")
            ui(wizard, "invoke", "Finish")
            assert wizard.wait(timeout=15) == 0
        finally:
            if wizard.poll() is None:
                close(wizard)
        verify_launch(dest, launch)
        assert (dest / "StatusMonitor.exe").is_file() and registered() == version
        return dest

    first = fresh_install(launch=False)
    batch(exe, "uninstall", "keep")
    assert not first.exists() and registered() is None
    record("Default Finish exited without launching, followed by keep-data removal")

    dest = fresh_install(launch=True)
    assert sql(hist, "SELECT count(*) FROM runs") == [(0,)]
    assert sql(desktop / "Monitoring/series.db", "SELECT count(*) FROM sessions") == [(0,)]
    record("Finish launched the selected installation without starting a measurement")
    same = subprocess.Popen([exe])
    try:
        ui(same, "wait", "Already installed")
        ui(same, "invoke", "Exit")
        assert same.wait(timeout=15) == 0
    finally:
        if same.poll() is None:
            close(same)
    verify_launch(dest, False)
    record("Same-version Exit closed Setup without launching a desktop process")
    assert (dest / "StatusMonitor.exe").is_file()
    record("User-selected new folder on a fixed drive outside the profile")
    child = subprocess.Popen([dest / "StatusMonitor.exe"])
    try:
        ui(child, "wait", "Start continuous monitoring")
        ui(child, "frame", "")
        record("Single system caption, double-click, minimize, restore, menu and resize hit tests")
        ui(child, "capture", evidence / "desktop-installed.png")
        ui(child, "invoke", "Settings")
        for control in ("Create backup","Restore backup","Open maintenance tool","Uninstall app"):
            ui(child, "wait", control)
        ui(child, "capture", evidence / "desktop-installed-settings.png")
        ui(child, "invoke", "Advanced tools")
        ui(child, "invoke", "Remote tests")
        ui(child, "wait", "Manage nodes")
        ui(child, "capture", evidence / "desktop-installed-remote.png")
        ui(child, "invoke", "Continuous monitoring")
        ui(child, "invoke", "Choose a test")
        ui(child, "invoke", "Start test")
        ui(child, "wait", "Review guidance")
        exported = temp / "desktop-report-export.json"
        ui(child, "invoke", "Export report")
        ui(child, "export-file", exported)
        ui(child, "wait", "Report saved")
        if not exported.is_file():
            # Only check fixture-derived basenames in the disposable runner's known folders.
            ((report_id,),) = sql(hist, "SELECT id FROM runs")
            suggested = f"StatusMonitor-report-{report_id[:8]}.json"
            folders = {"documents": shell_folder(5), "temp": temp, "working": Path.cwd(), "installed": dest}
            found = [label + "/" + name for label, folder in folders.items()
                     for name in (suggested, exported.name, exported.name + ".json") if (folder / name).is_file()]
            raise AssertionError(f"Export was acknowledged but the selected file is missing. Fixture matches: {found}")
        data = json.loads(exported.read_bytes())
        assert data["profile"] == "lab" and data["assessment"]["root_cause"] == "unknown"
        assert sql(hist, "SELECT id FROM runs") == [(data["id"],)]
        record("Native Save dialog exported the selected offline report")
        ui(child, "focus", "Test result")
        ui(child, "capture", evidence / "desktop-installed-result.png")
        ui(child, "invoke", "Review guidance")
        ui(child, "wait", "Review local checks")
        ui(child, "capture", evidence / "desktop-installed-guidance.png")
        for page, marker, name in (("Report history", "Saved reports", "history"),
                                   ("Continuous monitoring", "One-time test history", "overview")):
            ui(child, "invoke", page)
            ui(child, "wait", marker)
            ui(child, "capture", evidence / ("desktop-installed-" + name + ".png"))
        ui(child, "invoke", "Advanced tools")
        ui(child, "invoke", "Single target and local checks")
        ui(child, "wait", "Monitoring off")
        series = desktop / "Monitoring/series.db"
        assert sql(series, "SELECT count(*) FROM sessions") == [(0,)]
        ui(child, "wait", "Other modes and local checks")
        ui(child, "invoke", "60-second checkup")
        ui(child, "wait", "Stop monitoring")
        ui(child, "wait", "Trends")
        # Capture several actual CPU deltas after the first counter snapshot.
        ui(child, "frame", "")
        time.sleep(28)
        ui(child, "focus", "Trends")
        ui(child, "capture", evidence / "desktop-installed-monitoring.png")
        ui(child, "invoke", "Stop monitoring")
        ui(child, "wait", "Monitoring off")
        assert sql(series, "SELECT scope,state FROM sessions") == [("loopback", "stopped")]
        assert sql(series, "SELECT count(*) FROM points WHERE json_extract(data,'$.network.status')=200")[0][0] >= 3
        record("Installed manual monitoring, actual loopback samples, live timeline and stop")
        ui(child, "invoke", "Continuous monitoring")
        ui(child, "narrow", "")
        ui(child, "capture", evidence / "desktop-installed-compact.png")
        subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-File", "desktop/hosted-display.ps1",
                        str(child.pid)], check=True, timeout=100)

    finally:
        close(child)
    assert sql(hist, "SELECT profile,state FROM runs") == [("lab", "completed")]
    batch(exe, "uninstall", "delete-confirmed")
    assert not desktop.exists() and registered() is None and digest(sibling) == boundary
    record("Fresh RC setup, empty first launch, completed offline run and clean removal")


if __name__ == "__main__":
    run()
