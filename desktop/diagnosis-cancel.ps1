# Two actual UIA invocations on the dedicated runner's owned, already rendered result.
using namespace System.Windows.Automation
param([int]$WindowPid)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:GITHUB_JOB -ne 'windows-diagnosis' -or $env:GITHUB_HEAD_REF -ne 'codex/026g-history-diagnosis-agent') {
    throw 'Requires hosted diagnosis'
}
$app=Get-Process -Id $WindowPid
if ($app.Path -ne (Join-Path $env:RUNNER_TEMP 'history-case\StatusMonitor\StatusMonitor.exe')) { throw 'Wrong owner' }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$root=[AutomationElement]::FromHandle($app.MainWindowHandle)
function Get-DiagnosisButton([string]$Label) {
    $target=[PropertyCondition]::new([AutomationElement]::NameProperty,$Label)
    foreach ($item in $root.FindAll([TreeScope]::Descendants,$target)) {
        $pattern=$null
        if ($item.Current.IsEnabled -and $item.Current.ControlType -eq [ControlType]::Button -and
            $item.TryGetCurrentPattern([InvokePattern]::Pattern,[ref]$pattern)) {
            return $pattern
        }
    }
    throw 'Expected diagnosis button'
}
$start=Get-DiagnosisButton 'Analyze this selection'
$cancel=Get-DiagnosisButton 'Stop and clear analysis'
$start.Invoke()
$cancel.Invoke()
