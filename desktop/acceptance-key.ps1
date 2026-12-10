# Exercise the masked native dialog exclusively on the fresh Actions profile.
param([int]$WindowPid,[ValidateSet('save','replace','forget')][string]$Operation)
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true'){throw 'Disposable runner required'}
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$app = Get-Process -Id $WindowPid
if($app.ProcessName -ne 'StatusMonitor'){throw 'Unexpected window owner'}
$scope = [System.Windows.Automation.TreeScope]::Descendants
$condition = New-Object System.Windows.Automation.PropertyCondition (
    [System.Windows.Automation.AutomationElement]::ProcessIdProperty,$WindowPid)
$until=[DateTime]::UtcNow.AddSeconds(20)
do {
    $elements = [System.Windows.Automation.AutomationElement]::RootElement.FindAll($scope,$condition)
    $edit = $elements | Where-Object { $_.Current.IsPassword } | Select-Object -First 1
    $label = if ($Operation -eq 'forget') {'OK'} else {'Save'}
    $button = $elements | Where-Object { $_.Current.Name -eq $label -and $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::Button } | Select-Object -First 1
    if ($button -and ($edit -or $Operation -eq 'forget')) {
        if ($edit) {
            $edit.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue("desktop-test-fixture-$Operation")
        }
        $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        exit 0
    }
    Start-Sleep -Milliseconds 250
} while([DateTime]::UtcNow -lt $until)
throw 'Native credential dialog unavailable'
