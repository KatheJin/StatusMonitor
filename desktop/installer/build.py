"""Wrap an allowlisted portable build in a per-user MSI with an offline native UI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import urlopen
from uuid import UUID, uuid5
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

DESKTOP = Path(__file__).resolve().parents[1]
VERSION = (DESKTOP / "VERSION").read_text().strip()
UPGRADE = UUID("ccf47268-c393-4cd4-be55-85d194778b83")
WIX_HASH = "6ac824e1642d6f7277d0ed7ea09411a508f6116ba6fae0aa5f2c7daa2ff43d31"
ARP = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StatusMonitorDesktop"
WIX = "http://schemas.microsoft.com/wix/2006/wi"


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def guid(key):
    return str(uuid5(UPGRADE, key)).upper()


def ident(prefix, key):
    return prefix + hashlib.sha256(key.encode()).hexdigest()[:24]


def child(parent, tag, **attrs):
    return ET.SubElement(parent, tag, attrs)


def tools(work, cached=None):
    archive = work / "wix.zip"
    url = "https://github.com/wixtoolset/wix3/releases/download/wix3141rtm/wix314-binaries.zip"
    # Verify the private staging copy before extraction, regardless of transport.
    source_file = cached.open("rb") if cached is not None else urlopen(url, timeout=90)
    with source_file as source, archive.open("xb") as out:
        shutil.copyfileobj(source, out)
    if digest(archive) != WIX_HASH:
        raise ValueError("WiX tool checksum mismatch")
    folder = work / "wix"
    with ZipFile(archive) as zipfile:
        zipfile.extractall(folder)
    return folder


def compile_ui(output, app, version, msi=None, failure_fixture=False):
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory() as temp:
        meta = Path(temp) / "Version.cs"
        meta.write_text(f'[assembly:System.Reflection.AssemblyVersion("{version}.0")]', encoding="ascii")
        flags = ["/nologo", "/target:winexe", "/platform:x64", "/codepage:65001", "/optimize+",
                 "/resource:" + str(DESKTOP/"theme.json") + ",desktop-theme.json", "/r:System.Web.Extensions.dll", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Management.dll",
                 "/resource:" + str(app / "StatusMonitor.ico") + ",product-icon.ico", "/win32manifest:" + str(DESKTOP / "app.manifest"), "/win32icon:" + str(app / "StatusMonitor.ico")]
        if failure_fixture:
            flags.append('/define:ROLLBACK_REHEARSAL')
        if msi:
            flags.append("/resource:" + str(msi) + ",payload.msi")
            flags.append("/resource:" + str(app / "SHA256SUMS.txt") + ",program-files.txt")
        subprocess.run([csc, *flags, "/out:" + str(output), meta, DESKTOP / "Theme.cs", DESKTOP / "installer/Setup.cs", DESKTOP / "installer/Wizard.cs",
                        DESKTOP / "installer/Guard.cs"], check=True)


def wix_source(app, work, version, fail):
    doc = ET.Element("Wix", xmlns=WIX)
    product = child(doc, "Product", Id=guid("product/" + version), Name="Status Monitor Desktop",
                    Language="1033", Version=version, Manufacturer="Status Monitor", UpgradeCode=str(UPGRADE))
    child(product, "Package", InstallerVersion="500", Compressed="yes", InstallScope="perUser", InstallPrivileges="limited")
    # Keep the predecessor registered while the new payload executes. An early
    # nested removal can orphan its cached MSI on rollback for a standard user.
    child(product, "MajorUpgrade", Schedule="afterInstallExecute", DowngradeErrorMessage="A newer version is installed.")
    child(product, "MediaTemplate", EmbedCab="yes")
    for prop, value in (("ARPSYSTEMCOMPONENT", "1"), ("MSIRESTARTMANAGERCONTROL", "Disable"), ("REBOOT", "ReallySuppress")):
        child(product, "Property", Id=prop, Value=value)
    # Also resolve the selected path inside MSI maintenance and nested major-upgrade
    # removals, which can run without the bootstrapper's original directory property.
    location = child(product, "Property", Id="INSTALLFOLDER", Secure="yes")
    child(location, "RegistrySearch", Id="RegisteredFolder", Root="HKCU", Key=ARP,
          Name="InstallLocation", Type="raw", Win64="yes")
    child(product, "Property", Id="SMREQUESTEDFOLDER", Secure="yes")
    child(product, "CustomAction", Id="SelectRequestedFolder", Property="INSTALLFOLDER", Value="[SMREQUESTEDFOLDER]")
    sequence = child(product, "InstallExecuteSequence")
    child(sequence, "Custom", Action="SelectRequestedFolder", After="AppSearch").text = "NOT Installed AND SMREQUESTEDFOLDER"
    child(product, "Condition", Message="Windows x64 and transaction rollback are required.").text = "Installed OR (VersionNT64 AND NOT RollbackDisabled)"
    target = child(product, "Directory", Id="TARGETDIR", Name="SourceDir")
    programs = child(target, "Directory", Id="LocalAppDataFolder")
    install = child(programs, "Directory", Id="INSTALLFOLDER", Name="StatusMonitor Desktop Program")
    start = child(target, "Directory", Id="ProgramMenuFolder")
    desk = child(target, "Directory", Id="DesktopFolder")
    feature = child(product, "Feature", Id="Application", Title="Status Monitor", Level="1")
    desktop_feature = child(product, "Feature", Id="DesktopLink", Title="Desktop shortcut", Level="2")
    def component(directory, key, group=feature):
        cid = ident("C", key)
        comp = child(directory, "Component", Id=cid, Guid=guid("component/" + key), Win64="yes")
        child(comp, "RegistryValue", Root="HKCU", Key=r"Software\StatusMonitor\Desktop\Components",
              Name=cid, Value=version, Type="string", KeyPath="yes")
        child(group, "ComponentRef", Id=cid)
        return comp

    def add_folder(folder, directory):
        key = folder.relative_to(app).as_posix()
        comp = component(directory, "dir/" + key)
        child(comp, "RemoveFolder", Id=ident("R", key), On="uninstall")
        # Retire only shipped content hashes in the shared directory component.
        if tuple(map(int, version.split("."))) >= (0, 3, 3) and key == "application/ui/assets":
            for name in ("desktop-BefuJ10Q.js", "desktop-ByphtLju.css",  # 0.3.2
                         "desktop-aisVzoV6.js", "desktop-DRpEhVCf.css",  # 0.3.3
                         "desktop-B8msc4Il.js", "desktop-7DDR0Mq0.css",  # 0.3.4
                         "desktop-DFjNflLT.js", "desktop-DjivBQBU.css",  # 0.3.5 and 0.3.6 CSS
                         "desktop-Bnumys7z.js",  # 0.3.6
                         "desktop-CRd31lzY.css", "desktop-xTfK_GLu.js",  # 0.4.0 candidate
                         "desktop-MYd3lTpj.css", "desktop-DqPKORgp.js",  # 0.4.1 candidate
                         "desktop-CORHc2OK.css", "desktop-DJJnhFwD.js"):  # public 0.4.2 beta 2
                if not (folder / name).exists():
                    child(comp, "RemoveFile", Id=ident("Old", name), Name=name, On="install")
        for file in sorted(folder.iterdir()):
            rel = file.relative_to(app).as_posix()
            if file.is_dir():
                add_folder(file, child(directory, "Directory", Id=ident("D", rel), Name=file.name))
            else:
                child(comp, "File", Id=ident("F", rel), Name=file.name, Source=str(file), KeyPath="no")
    add_folder(app, install)
    admin = component(install, "registration")
    maintenance = work / "StatusMonitorMaintenance.exe"
    compile_ui(maintenance, app, version)
    child(admin, "File", Id="MaintenanceExe", Source=str(maintenance))
    for name, value in {"DisplayName": "Status Monitor Desktop", "DisplayVersion": version, "DisplayIcon": "[INSTALLFOLDER]StatusMonitor.exe",
                        "Publisher": "Status Monitor", "InstallLocation": "[INSTALLFOLDER]", "ProductCode": "[ProductCode]",
                        "UninstallString": '"[INSTALLFOLDER]StatusMonitorMaintenance.exe" --uninstall',
                        "ModifyPath": '"[INSTALLFOLDER]StatusMonitorMaintenance.exe"'}.items():
        child(admin, "RegistryValue", Root="HKCU", Key=ARP, Name=name, Type="string", Value=value)
    for directory, name, exe, group in ((start, "Status Monitor", "StatusMonitor", feature),
                                        (start, "Status Monitor Maintenance", "StatusMonitorMaintenance", feature),
                                        (desk, "Status Monitor", "StatusMonitor", desktop_feature)):
        comp = component(directory, directory.get("Id") + exe, group)
        child(comp, "Shortcut", Id=ident("S", comp.get("Id")), Name=name, Target="[INSTALLFOLDER]" + exe + ".exe",
              WorkingDirectory="INSTALLFOLDER")
    if fail:
        # A real deferred failure after file copying on the disposable runner only.
        child(product, "CustomAction", Id="TestInterrupt", Directory="SystemFolder",
              ExeCommand='"[SystemFolder]cmd.exe" /d /c exit 39', Execute="deferred", Return="check", Impersonate="yes")
        child(target, "Directory", Id="SystemFolder")
        child(sequence, "Custom", Action="TestInterrupt", After="InstallFiles").text = "NOT Installed"
    path = work / "product.wxs"
    ET.ElementTree(doc).write(path, encoding="utf-8", xml_declaration=True)
    return path


def build(portable, output, fixtures, wix_archive=None):
    app = portable / "StatusMonitor"
    output.mkdir(parents=True, exist_ok=False)
    build_info = json.loads((portable / "build.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        binaries = tools(work, wix_archive)
        versions = [(VERSION, False, output / "StatusMonitor-Setup-x64.exe")]
        if fixtures:
            if os.environ.get("GITHUB_ACTIONS") != "true":
                raise ValueError("Disposable Actions runner required")
            fixtures.mkdir(exist_ok=False)
            versions += [("0.3.6", False, fixtures / "old.exe"), (VERSION, True, fixtures / "interrupted.exe")]
        for i, (version, fail, exe) in enumerate(versions):
            stage = work / str(i)
            stage.mkdir()
            source = wix_source(app, stage, version, fail)
            obj = stage / "product.wixobj"
            msi = stage / "product.msi"
            subprocess.run([binaries / "candle.exe", "-nologo", "-arch", "x64", "-out", obj, source], check=True)
            subprocess.run([binaries / "light.exe", "-nologo", "-out", msi, obj], check=True)
            compile_ui(exe, app, version, msi, fail)
    archive = output / "StatusMonitor-Portable-x64.zip"
    shutil.copyfile(portable / "StatusMonitor-win-x64.zip", archive)
    if digest(archive) != build_info["sha256"]:
        raise ValueError("Portable ZIP differs from build report")
    sums = {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}
    shutil.copytree(app / "notices", output / "notices")
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
        shutil.copyfile(app / name, output / "notices" / name)
    inventory = []
    for info in sorted((app / "runtime/site").glob("*.dist-info")):
        notices = [p for p in info.rglob("*") if p.is_file() and
                   ("licenses" in p.relative_to(info).parts or p.name.lower().startswith(("license", "copying", "notice", "authors")))]
        if not notices:
            raise ValueError("Missing third-party notice for " + info.name)
        inventory.append({"distribution": info.name, "files": [p.relative_to(app).as_posix() for p in sorted(notices)]})
        for p in notices:
            dest = output / "notices" / info.name / p.relative_to(info)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dest)
    shutil.copyfile(app / "runtime/LICENSE.txt", output / "notices/CPython.txt")
    frontend = []
    for name in ("react", "react-dom", "scheduler", "lucide-react"):
        data = json.loads((DESKTOP.parent / "web/node_modules" / name / "package.json").read_text(encoding="utf-8"))
        frontend.append(dict(name=name, version=data["version"], license=data["license"], notice=name + ".txt"))
    (output / "notices/frontend.json").write_text(json.dumps(frontend, indent=2), encoding="utf-8")
    # Preserve an exact-version upstream source pointer alongside each wheel's own notices.
    from importlib.metadata import PathDistribution
    for wheel, info in zip(inventory, sorted((app / "runtime/site").glob("*.dist-info")), strict=True):
        meta = PathDistribution(info).metadata
        wheel["source_index"] = f"https://pypi.org/project/{meta['Name']}/{meta['Version']}/#files"
        wheel["declared_license"] = meta.get("License-Expression") or meta.get("License")
        wheel["license_classifiers"] = [c for c in meta.get_all("Classifier", []) if c.startswith("License ::")]
    print("Third-party notices:", len(inventory), "Python distributions,", len(frontend), "frontend packages; CPython and Microsoft SDK notices included.")
    (output / "notices/wheel-files.json").write_text(json.dumps(inventory, indent=2), encoding="utf-8")
    report = dict(version=VERSION, source=build_info["source"], signed=False, upgrade_code=str(UPGRADE),
                  product_code=guid("product/" + VERSION), wix="3.14.1", wix_sha256=WIX_HASH,
                  portable_build=build_info, sha256=sums)
    (output / "build-source.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    notices_root = output / "notices"
    with ZipFile(output / "Third-Party-Notices.zip", "x", compression=ZIP_DEFLATED) as bundle:
        for file in sorted(notices_root.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(notices_root))
    assets = sorted(p for p in output.iterdir() if p.is_file())
    (output / "SHA256SUMS.txt").write_text("".join(f"{digest(p)}  {p.name}\n" for p in assets), encoding="ascii")
    for p in assets:
        print(f"RELEASE ASSET {p.name} {p.stat().st_size} {digest(p)}")
    print("DISTRIBUTION " + json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("portable", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--wix-archive", type=Path, help="Local copy of the pinned WiX binaries ZIP")
    args = parser.parse_args()
    build(args.portable.resolve(), args.output.resolve(), args.fixtures, args.wix_archive)
