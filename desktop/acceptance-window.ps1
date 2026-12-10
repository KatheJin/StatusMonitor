# Runs only against the disposable runner's own unpacked application.
param([int]$WindowPid, [ValidateSet('wait','invoke','capture','narrow','restore','share-first','focus','dpi')][string]$Action, [string]$Value)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Disposable runner required' }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
$app = Get-Process -Id $WindowPid
if ($app.ProcessName -ne 'StatusMonitor') { throw 'Unexpected window owner' }
$deadline = [datetime]::UtcNow.AddSeconds(100)
while ($app.MainWindowHandle -eq 0 -and [datetime]::UtcNow -lt $deadline) {
    Start-Sleep -Milliseconds 200
    $app.Refresh()
    if ($app.HasExited) { throw 'Window closed' }
}
$handle = $app.MainWindowHandle
$root = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
if ($Action -eq 'dpi') {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public class WindowDpi {
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetWindowDpiAwarenessContext(IntPtr h);
    [DllImport("user32.dll")] public static extern bool AreDpiAwarenessContextsEqual(IntPtr left, IntPtr right);
}
'@
    $context = [WindowDpi]::GetWindowDpiAwarenessContext($handle)
    if (![WindowDpi]::AreDpiAwarenessContextsEqual($context,[IntPtr](-4))) { throw 'Per-monitor V2 awareness missing' }
    Write-Output ([WindowDpi]::GetDpiForWindow($handle))
    exit 0
}
if ($Action -in 'narrow','restore') {
    $window = $root.GetCurrentPattern([System.Windows.Automation.TransformPattern]::Pattern)
    if ($Action -eq 'narrow') { $window.Resize(680,590) }
    else { $window.Resize(1070,800) }
    exit 0
}
if ($Action -eq 'share-first') {
    $type = New-Object System.Windows.Automation.PropertyCondition (
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::CheckBox)
    $box = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants,$type)
    if (!$box) { throw 'No shareable report' }
    $box.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle()
    exit 0
}
if ($Action -eq 'capture') {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public class WindowCapture {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
}
'@
    $rect = New-Object WindowCapture+Rect
    if (![WindowCapture]::GetWindowRect($handle,[ref]$rect)) { throw 'Window bounds unavailable' }
    $bitmap = New-Object Drawing.Bitmap ($rect.Right-$rect.Left),($rect.Bottom-$rect.Top)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $dc = $graphics.GetHdc()
    try {
        if (![WindowCapture]::PrintWindow($handle,$dc,2)) { throw 'Window capture failed' }
    } finally { $graphics.ReleaseHdc($dc); $graphics.Dispose() }
    try {
        $colors = New-Object 'System.Collections.Generic.HashSet[int]'
        for ($y = 70; $y -lt $bitmap.Height-16; $y += 4) {
            for ($x = 12; $x -lt $bitmap.Width-12; $x += 4) {
                [void]$colors.Add($bitmap.GetPixel($x,$y).ToArgb())
            }
        }
        if ($colors.Count -lt 24) { throw 'Window capture does not contain rendered content' }
        $bitmap.Save($Value, [Drawing.Imaging.ImageFormat]::Png)
    } finally { $bitmap.Dispose() }
    exit 0
}
$condition = New-Object System.Windows.Automation.PropertyCondition (
    [System.Windows.Automation.AutomationElement]::NameProperty, $Value)
do {
    $element = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants,$condition)
    if ($element -and $element.Current.IsEnabled) {
        if ($Action -eq 'invoke') {
            $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        }
        if ($Action -eq 'focus') {
            $pattern = $null
            if ($element.TryGetCurrentPattern([System.Windows.Automation.ScrollItemPattern]::Pattern,[ref]$pattern)) {
                $pattern.ScrollIntoView()
            }
        }
        exit 0
    }
    $app.Refresh()
    if ($app.HasExited -or $app.MainWindowTitle -ne 'Status Monitor') { throw "Application unavailable: $($app.MainWindowTitle)" }
    Start-Sleep -Milliseconds 300
} while ([datetime]::UtcNow -lt $deadline)
$controls = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
$kinds = $controls | ForEach-Object { $_.Current.ControlType.ProgrammaticName } | Sort-Object -Unique
$known = @('Start test','Running','Test result','Review guidance','Waiting for the one-minute interval','Measurement stages','Refresh','Configure key','Replace key','Client stdio configuration','Operation unavailable. Check your selection and try again.')
$visible = $controls | ForEach-Object { if ($_.Current.Name -in $known) { $_.Current.Name } } | Sort-Object -Unique
throw "Window control '$Value' did not become ready. Known UI labels: $($visible -join ', '). Types: $($kinds -join ', ')"
