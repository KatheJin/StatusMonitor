# Windows 11 CI only. Use the supported Display Settings UI. Record the actual
# app-window DPI and restore the original choice without editing any registry policy.
param([int]$WindowPid)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Hosted Windows required' }
$app = Get-Process -Id $WindowPid
if ($app.ProcessName -ne 'StatusMonitor') { throw 'Unexpected capture owner' }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$tree = [Windows.Automation.TreeScope]::Descendants
$comboType = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::ComboBox)
$itemType = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::ListItem)
$captureScript = Join-Path $PSScriptRoot 'acceptance-window.ps1'
$evidence = Join-Path $env:RUNNER_TEMP 'evidence'
function AppDpi {
    $value = & powershell.exe -NoProfile -STA -File $captureScript $WindowPid dpi ''
    if ($LASTEXITCODE) { throw 'Installed-window DPI unavailable' }
    return [int]$value
}
function RecordDpi($before,$actual,$status) {
    @{initial_dpi=$before; dpi=$actual; awareness='PerMonitorV2'; result=$status} | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath (Join-Path $evidence 'installed-display.json')
    Write-Output "INSTALLED_DISPLAY $before $actual $status"
}
function FindSettings {
    foreach ($settings in @(Get-Process -Name SystemSettings -ErrorAction SilentlyContinue)) {
        if ($settings.MainWindowHandle -ne [IntPtr]::Zero) {
            return [Windows.Automation.AutomationElement]::FromHandle($settings.MainWindowHandle)
        }
    }
}
function FindScale($root) {
    foreach ($combo in $root.FindAll($tree,$comboType)) {
        if ($combo.Current.IsEnabled -and
            ($combo.Current.Name -match '^(Scale|Change the size of text, apps)' -or $combo.Current.AutomationId -match 'Scale.*Combo')) { return $combo }
    }
}
function SelectScale($combo,$percent) {
    $expand = $combo.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    if ($expand.Current.ExpandCollapseState -ne 'Expanded') { $expand.Expand() }
    foreach ($entry in $combo.FindAll($tree,$itemType)) {
        if ($entry.Current.Name -match ('^'+$percent+'%(\s|$)')) {
            $entry.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select()
            return $true
        }
    }
    $expand.Collapse()
    return $false
}
$original = AppDpi
if ($original -gt 96) {
    & powershell.exe -NoProfile -STA -File $captureScript $WindowPid capture (Join-Path $evidence 'desktop-installed-high-dpi.png')
    if ($LASTEXITCODE) { throw 'High-DPI capture failed' }
    RecordDpi $original $original 'observed'
    return
}
$changed = $false
$root = $null
$combo = $null
$result = 'scale_control_unavailable'
$actual = $original
try {
    $null = Start-Process -FilePath 'ms-settings:display' -PassThru
    $end = [datetime]::UtcNow.AddSeconds(10)
    do {
        $root = FindSettings
        if ($root) { $combo = FindScale $root }
        if (!$combo) { Start-Sleep -Milliseconds 300 }
    } while (!$combo -and [datetime]::UtcNow -lt $end)
    if ($combo) {
        # Only change the already-confirmed 100% setting. Preserve custom scales.
        $selected = $combo.GetCurrentPattern([Windows.Automation.SelectionPattern]::Pattern).Current.GetSelection()
        if ($selected.Count -eq 1 -and $selected[0].Current.Name -match '^100%(\s|$)') {
            $changed = SelectScale $combo 150
            if (!$changed) { $changed = SelectScale $combo 125 }
            if ($changed) {
                $end = [datetime]::UtcNow.AddSeconds(8)
                do { $actual = AppDpi } while ($actual -le 96 -and [datetime]::UtcNow -lt $end)
                if ($actual -gt 96) {
                    & powershell.exe -NoProfile -STA -File $captureScript $WindowPid capture (Join-Path $evidence 'desktop-installed-high-dpi.png')
                    if ($LASTEXITCODE) { throw 'High-DPI capture failed' }
                    $result = 'observed'
                } else { $result = 'display_did_not_rescale' }
            }
        }
    }
} catch {
    if ($changed) { throw }
    $result = 'scale_control_unavailable'
} finally {
    if ($changed) {
        $combo = FindScale (FindSettings)
        if (!$combo -or !(SelectScale $combo 100)) { throw 'Could not restore hosted display scale' }
    }
    if ($root) {
        $window = $null
        if ($root.TryGetCurrentPattern([Windows.Automation.WindowPattern]::Pattern,[ref]$window)) { $window.Close() }
    }
    RecordDpi $original $actual $result
}
