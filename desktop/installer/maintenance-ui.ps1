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
if ($purge.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState -ne 'Off') { throw 'Deletion must be opt-in' }
$button = Find-Name $window ('Uninstall' + [char]0x2026) $scope::Descendants
if (!$button -or ![MaintenanceDialog]::PostMessage([IntPtr]$button.Current.NativeWindowHandle,0xF5,[IntPtr]::Zero,[IntPtr]::Zero)) { throw 'Uninstall unavailable' }
do {
    $yes = Find-Name $window 'Yes' $scope::Descendants
    if ($yes) { break }
    Start-Sleep -Milliseconds 200
} while ([DateTime]::UtcNow -lt $deadline)
if (!$yes) { throw 'Explicit keep-data confirmation unavailable' }
$yes.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
if (!$owner.WaitForExit(90000) -or $owner.ExitCode) { throw 'Registered uninstall did not complete' }
