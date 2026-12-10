# Exercise the same current-user uninstall command used by Windows Installed apps.
param([Parameter(Mandatory)][string]$InstalledFolder)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Hosted runner required' }
$expected = [IO.Path]::Combine($InstalledFolder, 'StatusMonitorMaintenance.exe')
$key = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\StatusMonitorDesktop'
if ($key.UninstallString -ne ('"' + $expected + '" --uninstall')) { throw 'Unexpected uninstall registration' }
$entry = Start-Process -FilePath $expected -ArgumentList '--uninstall' -PassThru
if (!$entry.WaitForExit(15000) -or $entry.ExitCode) { throw 'Uninstall entry unavailable' }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class MaintenanceDialog {
    [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr hwnd,uint msg,IntPtr w,IntPtr l);
    [DllImport("user32.dll")] public static extern IntPtr GetLastActivePopup(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern IntPtr GetDlgItem(IntPtr dialog,int id);
    [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr hwnd,uint command);
    [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hwnd,uint msg,IntPtr w,IntPtr l);
}
'@
$auto = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]
function Find-Name($parent, $text, $where) {
    $condition = [Windows.Automation.PropertyCondition]::new($auto::NameProperty, $text)
    $parent.FindFirst($where, $condition)
}
$deadline = [DateTime]::UtcNow.AddSeconds(30)
do {
    $window = Find-Name $auto::RootElement 'Status Monitor Maintenance' $scope::Children
    if ($null -ne $window) { break }
    Start-Sleep -Milliseconds 200
} while ([DateTime]::UtcNow -lt $deadline)
if (!$window) { throw 'Registered maintenance window unavailable' }
$owner = Get-Process -Id $window.Current.ProcessId
$purge = Find-Name $window 'Also delete private desktop data' $scope::Descendants
if (!$purge) { throw 'Private data checkbox unavailable' }
$check = [IntPtr]$purge.Current.NativeWindowHandle
if ($check -eq [IntPtr]::Zero -or ![MaintenanceDialog]::IsWindowEnabled($check)) { throw 'Expected a native enabled checkbox' }
# BM_GETCHECK measures the system checkbox. Exercise both positions before uninstalling at its default.
foreach ($expectedState in @(0,1,0)) {
    $state = [MaintenanceDialog]::SendMessage($check,0xF0,[IntPtr]::Zero,[IntPtr]::Zero).ToInt32()
    if ($state -ne $expectedState) { throw "Unexpected private-data choice: expected $expectedState, observed $state" }
    if ($expectedState -eq 1 -or !$toggled) {
        [void][MaintenanceDialog]::SendMessage($check,0xF5,[IntPtr]::Zero,[IntPtr]::Zero)
        $toggled = $true
    }
}
$button = Find-Name $window ('Uninstall' + [char]0x2026) $scope::Descendants
if (!$button -or ![MaintenanceDialog]::PostMessage([IntPtr]$button.Current.NativeWindowHandle,0xF5,[IntPtr]::Zero,[IntPtr]::Zero)) { throw 'Uninstall unavailable' }
# The Yes/No confirmation is a separate owned native dialog. IDYES and IDNO
# are stable across the three Windows UI languages.
$rootHandle = [IntPtr]$window.Current.NativeWindowHandle
$yes = [IntPtr]::Zero
do {
    $dialog = [MaintenanceDialog]::GetLastActivePopup($rootHandle)
    if ($dialog -ne $rootHandle -and [MaintenanceDialog]::GetWindow($dialog,4) -eq $rootHandle) {
        $yes = [MaintenanceDialog]::GetDlgItem($dialog,6)
        $no = [MaintenanceDialog]::GetDlgItem($dialog,7)
        if ($yes -ne [IntPtr]::Zero -and $no -ne [IntPtr]::Zero) { break }
    }
    Start-Sleep -Milliseconds 200
} while ([DateTime]::UtcNow -lt $deadline)
if ($yes -eq [IntPtr]::Zero -or $no -eq [IntPtr]::Zero) { throw 'Explicit keep-data confirmation unavailable' }
if (![MaintenanceDialog]::PostMessage($yes,0xF5,[IntPtr]::Zero,[IntPtr]::Zero)) { throw 'Could not confirm keep-data uninstall' }
if (!$owner.WaitForExit(90000) -or $owner.ExitCode) { throw 'Registered uninstall did not complete' }
