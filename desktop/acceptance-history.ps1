# Loaded only by acceptance-window.ps1 with a verified, PID-owned native window.
using namespace System.Windows.Automation
if ($env:GITHUB_JOB -ne 'windows-history-mcp' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:GITHUB_ACTIONS -ne 'true' -or !$root -or $setupWindow -or
    $app.Path -ne (Join-Path $env:RUNNER_TEMP 'history-case\StatusMonitor\StatusMonitor.exe')) {
    throw 'Requires the hosted history job'
}
Add-Type -AssemblyName System.Windows.Forms
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class HistoryWindow {
    [DllImport("user32.dll")] public static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr handle);
}
'@

function Invoke-HistoryControl([string]$Label, [string]$Operation='press') {
    [Console]::Error.WriteLine('control-line-' + $MyInvocation.ScriptLineNumber)
    $condition = [PropertyCondition]::new([AutomationElement]::NameProperty, $Label)
    $end = [DateTime]::UtcNow.AddSeconds(24)
    do {
        try {
            foreach ($item in $root.FindAll([TreeScope]::Descendants, $condition)) {
                if (!$item.Current.IsEnabled) { continue }
                if ($Operation -eq 'wait') { return }
                $pattern = $null
                if ($Operation -eq 'check') {
                    if (!$item.TryGetCurrentPattern([TogglePattern]::Pattern,[ref]$pattern)) { continue }
                    if ($pattern.Current.ToggleState -eq [ToggleState]::Off) { $pattern.Toggle() }
                    return
                }
                if ($Operation -eq 'seconds') {
                    if ($item.Current.ControlType -ne [ControlType]::ComboBox) { continue }
                    if ($item.TryGetCurrentPattern([ScrollItemPattern]::Pattern,[ref]$pattern)) {
                        $pattern.ScrollIntoView()
                    }
                    [void][HistoryWindow]::SetForegroundWindow($handle)
                    $item.SetFocus()
                    Start-Sleep -Milliseconds 200
                    if ($item.Current.HasKeyboardFocus -and [HistoryWindow]::GetForegroundWindow() -eq $handle) {
                        # The closed list has only 60 s and 1 s. Never send keys outside this window.
                        [System.Windows.Forms.SendKeys]::SendWait('{END}')
                        Start-Sleep -Milliseconds 200
                        return
                    }
                    $expand = $item.GetCurrentPattern([ExpandCollapsePattern]::Pattern)
                    $expand.Expand()
                    Invoke-HistoryControl '1 s' 'choose'
                    if ($expand.Current.ExpandCollapseState -eq [ExpandCollapseState]::Expanded) {
                        $expand.Collapse()
                    }
                    return
                }
                if ($Operation -eq 'choose' -and
                    $item.TryGetCurrentPattern([SelectionItemPattern]::Pattern,[ref]$pattern)) {
                    $pattern.Select()
                    return
                }
                if ($Operation -eq 'open' -and
                    $item.TryGetCurrentPattern([ExpandCollapsePattern]::Pattern,[ref]$pattern)) {
                    if ($pattern.Current.ExpandCollapseState -ne [ExpandCollapseState]::Expanded) {
                        $pattern.Expand()
                    }
                    return
                }
                if ($item.TryGetCurrentPattern([InvokePattern]::Pattern,[ref]$pattern)) {
                    $pattern.Invoke()
                    return
                }
            }
        } catch [ElementNotAvailableException] {
            # WebView can replace the previous render while a report is loading.
        }
        Start-Sleep -Milliseconds 150
    } while (!$app.HasExited -and [DateTime]::UtcNow -lt $end)
    throw "Missing control $Label"
}

function Open-HistoryReport {
    Invoke-HistoryControl 'Report history'
    Invoke-HistoryControl 'Full session'
    Invoke-HistoryControl 'Share this selection with local MCP' 'open'
    Invoke-HistoryControl 'Gateway' 'check'
    Invoke-HistoryControl 'Reference 1' 'check'
    Invoke-HistoryControl 'Reference 2' 'check'
    Invoke-HistoryControl 'Latency statistics' 'check'
    Invoke-HistoryControl 'Compare with other approved windows' 'check'
    Invoke-HistoryControl 'Finest interval' 'seconds'
}
function Open-HistorySettings {
    Invoke-HistoryControl 'Settings'
    Invoke-HistoryControl ('Monitoring history '+[char]0xb7+' Local MCP') 'open'
}
switch ($Value) {
    'cancel' {
        Open-HistoryReport
        Invoke-HistoryControl 'Preview access'
        Invoke-HistoryControl 'Cancel preview'
        Invoke-HistoryControl 'Preview access' 'wait'
    }
    { $_ -in 'grant','confirm' } {
        if ($Value -eq 'grant') { Open-HistoryReport }
        Invoke-HistoryControl 'Preview access'
        Invoke-HistoryControl 'Confirm access'
        Invoke-HistoryControl ('Enabled. Copy the configuration in Settings '+[char]0x2192+' Monitoring history, reconnect, then revoke there when done.') 'wait'
    }
    'copy' {
        Open-HistorySettings
        [void][HistoryWindow]::SetForegroundWindow($handle)
        $sequence = [HistoryWindow]::GetClipboardSequenceNumber()
        Invoke-HistoryControl 'Copy Codex local configuration (TOML)'
        $end = [DateTime]::UtcNow.AddSeconds(10)
        while ($sequence -eq [HistoryWindow]::GetClipboardSequenceNumber()) {
            if ([DateTime]::UtcNow -gt $end) { throw 'No clipboard write' }
            Start-Sleep -Milliseconds 100
        }
        # Only the parent reads this private pipe. Never log the clipboard or build a substitute.
        $snippet = [System.Windows.Forms.Clipboard]::GetText()
        if (!$snippet.StartsWith('[mcp_servers.status-monitor-history]')) { throw 'Unexpected clipboard' }
        [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($snippet))
    }
    { $_ -in 'revoke','settings-revoke' } {
        if ($Value -eq 'settings-revoke') { Open-HistorySettings }
        Invoke-HistoryControl 'Revoke all monitoring history access'
        Invoke-HistoryControl 'No shared monitoring history' 'wait'
    }
    'review' {
        Invoke-HistoryControl 'Report history'
        Invoke-HistoryControl 'Full session'
        Invoke-HistoryControl 'Check selected evidence'
        # Native review shows the first 16 of the sample's 24 event rows.
        Invoke-HistoryControl ('Review incidents '+[char]0xb7+' Partial list') 'wait'
    }
    default { throw 'Unsupported acceptance step' }
}
