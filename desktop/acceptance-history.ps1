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
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,uint msg,IntPtr w,IntPtr l);
    [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr h,int id);
    delegate bool Each(IntPtr h,IntPtr state);
    [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint thread,Each f,IntPtr state);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent,Each f,IntPtr state);
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h,uint which);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    static extern IntPtr SendMessageTimeout(IntPtr h,uint msg,IntPtr w,System.Text.StringBuilder text,
                                           uint flags,uint ms,out IntPtr result);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out int id);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    static extern int GetClassName(IntPtr h,System.Text.StringBuilder name,int length);
    static bool Matches(IntPtr h,string kind,string text) {
        var name=new System.Text.StringBuilder(64);
        if(GetClassName(h,name,name.Capacity)==0 || name.ToString()!=kind) return false;
        var value=new System.Text.StringBuilder(128);
        IntPtr count;
        return SendMessageTimeout(h,0x000d,(IntPtr)value.Capacity,value,2,500,out count)!=IntPtr.Zero &&
               value.ToString()==text;
    }
    public static bool ConfirmExit(IntPtr h,int pid) {
        int owner;
        uint thread=GetWindowThreadProcessId(h,out owner);
        if(thread==0 || owner!=pid || IsWindowEnabled(h)) return false;
        // A hosted desktop need not activate the popup. Match only our own modal question.
        bool posted=false;
        EnumThreadWindows(thread,(dialog,p)=>{
            if(GetWindow(dialog,4)!=h || !IsWindowVisible(dialog) ||
               !Matches(dialog,"#32770","Status Monitor")) return true;
            var yes=GetDlgItem(dialog,6);
            if(yes==IntPtr.Zero || !IsWindowEnabled(yes) || !IsWindowVisible(yes) ||
               GetDlgItem(dialog,7)==IntPtr.Zero) return true;
            bool expected=false;
            EnumChildWindows(dialog,(child,x)=>{
                expected=IsWindowVisible(child) && Matches(child,"Static",
                    "Closing stops monitoring. Minimize to keep it running. Stop and exit?");
                return !expected;
            },IntPtr.Zero);
            // WM_COMMAND / BN_CLICKED / IDYES, only for the verified button.
            posted=expected && PostMessage(dialog,0x0111,(IntPtr)6,yes);
            return !posted;
        },IntPtr.Zero);
        return posted;
    }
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
                if ($Operation -eq 'copy') {
                    if ($item.Current.ControlType -ne [ControlType]::Button) { continue }
                    if ($item.TryGetCurrentPattern([ScrollItemPattern]::Pattern,[ref]$pattern)) {
                        $pattern.ScrollIntoView()
                    }
                    [void][HistoryWindow]::SetForegroundWindow($handle)
                    $item.SetFocus()
                    Start-Sleep -Milliseconds 200
                    if ($item.Current.HasKeyboardFocus -and [HistoryWindow]::GetForegroundWindow() -eq $handle) {
                        [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
                        return
                    }
                    # No keyboard input outside the focused product control.
                    $pattern = $null
                }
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
if ($Value -like 'control-*' -and $env:GITHUB_HEAD_REF -ne 'codex/026f-mcp-monitor-control') {
    throw 'Unexpected control acceptance branch'
}
switch ($Value) {
    'control-enable' {
        Invoke-HistoryControl 'Settings'
        Invoke-HistoryControl 'Enable control for this window'
        Invoke-HistoryControl 'Revoke and disable control' 'wait'
        Invoke-HistoryControl 'Continuous monitoring'
        Invoke-HistoryControl 'Waiting for a local client' 'wait'
    }
    'control-pair' {
        Invoke-HistoryControl 'Connection number matches' 'wait'
        $labels = $root.FindAll([TreeScope]::Descendants, [Condition]::TrueCondition)
        foreach ($element in $labels) {
            $text = $element.Current.Name
            if ($text -cmatch '^[a-f0-9]{12}$') {
                [Console]::Out.WriteLine($text)
                break
            }
        }
    }
    'control-approve' {
        Invoke-HistoryControl 'Connection number matches' 'check'
        Invoke-HistoryControl 'Approve once'
        Invoke-HistoryControl 'Approved once, waiting for start' 'wait'
    }
    'control-running' {
        Invoke-HistoryControl 'Started externally' 'wait'
        Invoke-HistoryControl 'Monitoring active' 'wait'
        Invoke-HistoryControl 'Stop monitoring' 'wait'
    }
    'control-manual' { Invoke-HistoryControl 'Stop monitoring' }
    'control-close' {
        Invoke-HistoryControl 'Stop monitoring' 'wait'
        # WM_SYSCOMMAND / SC_CLOSE follows the title-bar X (UserClosing). A bare
        # WM_CLOSE is classified as TaskManagerClosing and skips the user prompt.
        if (![HistoryWindow]::PostMessage($handle,0x0112,[IntPtr]0xF060,[IntPtr]::Zero)) { throw 'Close failed' }
        $end = [DateTime]::UtcNow.AddSeconds(15)
        do {
            if ([HistoryWindow]::ConfirmExit($handle,$WindowPid)) {
                [Console]::Out.WriteLine('confirmed')
                return
            }
            Start-Sleep -Milliseconds 100
        } while ([DateTime]::UtcNow -lt $end)
        throw 'Expected stop and exit confirmation'
    }
    'control-disable' {
        Invoke-HistoryControl 'Revoke and disable control'
        Invoke-HistoryControl 'Start continuous monitoring' 'wait'
    }
    'control-stopped' { Invoke-HistoryControl 'Stopped and saved' 'wait' }
    'control-detached' {
        Invoke-HistoryControl 'Client disconnected' 'wait'
        Invoke-HistoryControl 'Monitoring active' 'wait'
    }
    'control-complete' { Invoke-HistoryControl 'Completed and saved' 'wait' }
    'control-home' {
        Invoke-HistoryControl 'Continuous monitoring'
        Invoke-HistoryControl 'Start continuous monitoring' 'wait'
    }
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
    { $_ -in 'copy','control-copy' } {
        if ($Value -eq 'control-copy') {
            Invoke-HistoryControl 'Settings'
            Invoke-HistoryControl ('MCP '+[char]0xb7+' TOML / JSON') 'open'
            $button = 'Copy Control '+[char]0xb7+' config.toml'
            $prefix = '[mcp_servers.status-monitor-control]'
        } else {
            Open-HistorySettings
            $button = 'Copy Codex local configuration (TOML)'
            $prefix = '[mcp_servers.status-monitor-history]'
        }
        [void][HistoryWindow]::SetForegroundWindow($handle)
        $sequence = [HistoryWindow]::GetClipboardSequenceNumber()
        Invoke-HistoryControl $button 'copy'
        $manual = [PropertyCondition]::new([AutomationElement]::NameProperty,'Press Ctrl+C to copy the selection')
        $copiedSelection = $false
        $end = [DateTime]::UtcNow.AddSeconds(10)
        while ($sequence -eq [HistoryWindow]::GetClipboardSequenceNumber()) {
            if ([DateTime]::UtcNow -gt $end) { throw 'No clipboard write' }
            # Snippet selects the real readonly textarea if WebView declined clipboard.writeText.
            # Require its fallback notice, exact target and keyboard focus before copying.
            if (!$copiedSelection -and $root.FindFirst([TreeScope]::Descendants,$manual)) {
                $edits = [PropertyCondition]::new([AutomationElement]::ControlTypeProperty,[ControlType]::Edit)
                foreach ($edit in $root.FindAll([TreeScope]::Descendants,$edits)) {
                    $valuePattern = $null
                    if ($edit.Current.HasKeyboardFocus -and
                        $edit.TryGetCurrentPattern([ValuePattern]::Pattern,[ref]$valuePattern) -and
                        $valuePattern.Current.IsReadOnly -and $valuePattern.Current.Value.StartsWith($prefix) -and
                        [HistoryWindow]::GetForegroundWindow() -eq $handle) {
                        [System.Windows.Forms.SendKeys]::SendWait('^c')
                        $copiedSelection = $true
                        [Console]::Error.WriteLine('manual-selection-copy')
                        break
                    }
                }
            }
            Start-Sleep -Milliseconds 100
        }
        # Only the parent reads this private pipe. Never log the clipboard or build a substitute.
        $snippet = [System.Windows.Forms.Clipboard]::GetText()
        if (!$snippet.StartsWith($prefix)) { throw 'Unexpected clipboard' }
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
