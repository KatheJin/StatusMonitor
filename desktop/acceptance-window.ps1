# Runs only against the disposable runner's own unpacked application.
param([int]$WindowPid, [ValidateSet('wait','invoke','capture','narrow','restore','share-first','focus','dpi','size','export-file','setup-folder','setup-language','frame')][string]$Action, [string]$Value)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Disposable runner required' }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
$app = Get-Process -Id $WindowPid
$setupWindow = $app.ProcessName -eq 'StatusMonitor-Setup-x64'
if ($setupWindow) {
    $allowed = $Action -in @('capture','setup-folder','setup-language') -or ($Action -eq 'invoke' -and $Value -in @('Next','Back','Install','Upgrade','Return to location','Finish','Open Status Monitor','Exit')) -or
        ($Action -eq 'wait' -and $Value -in @('Next','Install','Upgrade','Finish','Installation complete','Already installed','Move to another folder',('Open uninstall options'+[char]0x2026)))
    if (!$allowed) { throw 'Unexpected setup action' }
} elseif ($app.ProcessName -ne 'StatusMonitor') { throw 'Unexpected window owner' }
Add-Type @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class ProductWindow {
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    delegate bool Each(IntPtr h, IntPtr state);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each f,IntPtr state);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out int id);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder caption,int length);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int width,int height,uint flags);
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int left,top,right,bottom;}
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Rect rect);
    public static IntPtr Find(int pid) {
        var found=IntPtr.Zero;
        EnumWindows((h,p)=>{
            int owner; GetWindowThreadProcessId(h,out owner);
            if(owner!=pid || !IsWindowVisible(h)) return true;
            var caption=new StringBuilder(80);GetWindowText(h,caption,80);
            if(caption.ToString()!="Status Monitor") return true;
            found=h;return false;
        },IntPtr.Zero);
        return found;
    }
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent,Each f,IntPtr state);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder name,int length);
    [DllImport("user32.dll",CharSet=CharSet.Unicode,EntryPoint="SendMessageW")]
    static extern IntPtr SetText(IntPtr h,uint msg,IntPtr count,string value);
    [DllImport("user32.dll",CharSet=CharSet.Unicode,EntryPoint="SendMessageW")]
    static extern IntPtr ReadText(IntPtr h,uint msg,IntPtr count,StringBuilder value);
    [DllImport("user32.dll")] static extern bool IsChild(IntPtr parent,IntPtr child);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr window);
    public static bool ClickSetupStep(IntPtr parent,IntPtr button,int pid,string label) {
        int owner;
        GetWindowThreadProcessId(button,out owner);
        if (owner!=pid || !IsChild(parent,button) || !IsWindowEnabled(button) || !IsWindowVisible(button)) return false;
        var caption=new StringBuilder(40);
        ReadText(button,0x000d,(IntPtr)caption.Capacity,caption);
        if ((label!="Next" && label!="Back" && label!="Install" && label!="Upgrade" && label!="Return to location" && label!="Finish" && label!="Open Status Monitor" && label!="Exit") || caption.ToString()!=label) return false;
        return PostMessage(button,0x00f5,IntPtr.Zero,IntPtr.Zero);
    }
    [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
    public static bool SelectLanguage(IntPtr parent,int pid,int index) {
        bool changed=false;
        EnumChildWindows(parent,(h,p)=>{
            int owner; GetWindowThreadProcessId(h,out owner);
            if (owner!=pid || !IsWindowVisible(h) || !IsWindowEnabled(h) ||
                !WindowClass(h).StartsWith("WindowsForms10.COMBOBOX.",StringComparison.OrdinalIgnoreCase)) return true;
            if (EditMessage(h,0x14e,(IntPtr)index,IntPtr.Zero).ToInt32()!=index) return false; // CB_SETCURSEL
            // Notify the WinForms parent of CBN_SELCHANGE just as a user selection does.
            EditMessage(GetParent(h),0x111,(IntPtr)(0x10000|(GetDlgCtrlID(h)&0xffff)),h);
            changed=true;
            return false;
        },IntPtr.Zero);
        return changed;
    }
    public static bool SetSetupFolder(IntPtr parent,int pid,string path) {
        bool ready=false;
        EnumChildWindows(parent,(h,p)=>{
            int owner; GetWindowThreadProcessId(h,out owner);
            if (owner!=pid || !IsWindowVisible(h)) return true;
            var name=new StringBuilder(256); GetClassName(h,name,name.Capacity);
            if (!name.ToString().StartsWith("WindowsForms10.EDIT.",StringComparison.OrdinalIgnoreCase)) return true;
            var value=new StringBuilder(path.Length+2);
            SetText(h,0x000c,IntPtr.Zero,path);
            ReadText(h,0x000d,(IntPtr)value.Capacity,value);
            ready=value.ToString()==path;
            return !ready;
        },IntPtr.Zero);
        return ready;
    }
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h,uint flag);
    [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,uint msg,IntPtr w,IntPtr l);
    static string WindowClass(IntPtr h) {
        var name=new StringBuilder(256); GetClassName(h,name,name.Capacity); return name.ToString();
    }
    [DllImport("user32.dll",EntryPoint="SendMessageW")] static extern IntPtr EditMessage(IntPtr h,uint msg,IntPtr w,IntPtr l);
    public static string SaveReport(IntPtr parent,int pid,string path) {
        string state="waiting for the owned file dialog";
        EnumWindows((h,p)=>{
            int owner; GetWindowThreadProcessId(h,out owner);
            if (owner!=pid || GetAncestor(h,3)!=parent || WindowClass(h)!="#32770" || !IsWindowVisible(h)) return true;
            IntPtr edit=IntPtr.Zero, button=IntPtr.Zero;
            var controls=new System.Collections.Generic.List<string>();
            EnumChildWindows(h,(child,x)=>{
                if (!IsWindowVisible(child)) return true;
                var kind=WindowClass(child);
                int id=GetDlgCtrlID(child);
                if (kind=="Button" && id==1) button=child;
                if (kind=="Edit") {
                    var current=new StringBuilder(128);
                    ReadText(child,0x000d,(IntPtr)current.Capacity,current);
                    if (System.Text.RegularExpressions.Regex.IsMatch(current.ToString(),
                        @"^StatusMonitor-report-[0-9a-f]{8}(\.json)?$") || current.ToString()==path) edit=child;
                }
                if (kind=="Button" || kind=="Edit") controls.Add(kind+"#"+id);
                return true;
            },IntPtr.Zero);
            state="owned file dialog, controls "+String.Join(",",controls.ToArray());
            if (edit==IntPtr.Zero) return true;
            // Deliver ordinary edit input so the shell updates the selected filename as well as the displayed text.
            EditMessage(edit,0x00b1,IntPtr.Zero,(IntPtr)(-1)); // EM_SETSEL
            foreach (char ch in path) EditMessage(edit,0x0102,(IntPtr)(int)ch,(IntPtr)1); // WM_CHAR

            var readback=new StringBuilder(path.Length+2);
            ReadText(edit,0x000d,(IntPtr)readback.Capacity,readback);
            if (readback.ToString()!=path) {state="filename was not accepted";return true;}
            // Let queued shell selection notifications settle before accepting the modal.
            System.Threading.Thread.Sleep(500);
            bool posted=button!=IntPtr.Zero ? PostMessage(button,0x00f5,IntPtr.Zero,IntPtr.Zero)
                                            : PostMessage(h,0x0111,(IntPtr)1,IntPtr.Zero);
            if (posted) state="submitted";
            return !posted;
        },IntPtr.Zero);
        return state;
    }
    [StructLayout(LayoutKind.Sequential)] struct Pt { public int x, y; }
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h,out Rect r);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h,ref Pt p);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetSystemMenu(IntPtr h,bool revert);
    [DllImport("user32.dll")] static extern uint GetMenuState(IntPtr menu,uint item,uint flags);
    public static bool ClickCaption(IntPtr h,IntPtr button,int pid) {
        int owner;
        GetWindowThreadProcessId(button,out owner);
        return owner==pid && IsChild(h,button) && IsWindowVisible(button) && IsWindowEnabled(button)
            && WindowClass(button).StartsWith("WindowsForms10.BUTTON.",StringComparison.OrdinalIgnoreCase)
            && PostMessage(button,0x00f5,IntPtr.Zero,IntPtr.Zero); // BM_CLICK
    }
    static IntPtr ScreenPoint(IntPtr h,int x,int y) {
        var p=new Pt{x=x,y=y}; if(!ClientToScreen(h,ref p)) throw new InvalidOperationException("Client bounds unavailable");
        return new IntPtr((p.y<<16)|(p.x&0xffff));
    }
    public static bool CheckFrame(IntPtr h) {
        Rect r; if(!GetClientRect(h,out r) || IsZoomed(h)) return false;
        int unit=(int)GetDpiForWindow(h);
        var drag=ScreenPoint(h,r.right/2,20*unit/96);
        var snap=ScreenPoint(h,r.right-69*unit/96,20*unit/96);
        var close=ScreenPoint(h,r.right-23*unit/96,20*unit/96);
        if(EditMessage(h,0x84,IntPtr.Zero,drag).ToInt32()!=2 || EditMessage(h,0x84,IntPtr.Zero,snap).ToInt32()!=9 ||
           EditMessage(h,0x84,IntPtr.Zero,close).ToInt32()!=20) return false;
        if(EditMessage(h,0x84,IntPtr.Zero,ScreenPoint(h,r.right-115*unit/96,20*unit/96)).ToInt32()!=8 ||
           EditMessage(h,0x84,IntPtr.Zero,ScreenPoint(h,20*unit/96,20*unit/96)).ToInt32()!=3 ||
           EditMessage(h,0x84,IntPtr.Zero,ScreenPoint(h,r.right/2,2)).ToInt32()!=12) return false;
        var menu=GetSystemMenu(h,false);
        if(menu==IntPtr.Zero || GetMenuState(menu,0xf010,0)==uint.MaxValue || GetMenuState(menu,0xf000,0)==uint.MaxValue) return false;
        EditMessage(h,0xa3,(IntPtr)2,drag);
        if(!IsZoomed(h)) return false;
        GetClientRect(h,out r);
        EditMessage(h,0xa3,(IntPtr)2,ScreenPoint(h,r.right/2,20*unit/96));
        return !IsZoomed(h);
    }
    public static string Dimensions(IntPtr h) {
        Rect r;
        if (!GetWindowRect(h,out r) || !IsWindowVisible(h)) throw new InvalidOperationException("Window bounds unavailable");
        return (r.right-r.left) + "x" + (r.bottom-r.top);
    }
    public static bool Size(IntPtr h,int width,int height) {
        return SetWindowPos(h,IntPtr.Zero,0,0,width,height,0x216);
    }
}
'@
[void][ProductWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
$deadline = [datetime]::UtcNow.AddSeconds(100)
do {
    if ($setupWindow) {
        $app.Refresh()
        $handle = if ($app.MainWindowTitle -eq 'Status Monitor Setup') { $app.MainWindowHandle } else { [IntPtr]::Zero }
    } else { $handle = [ProductWindow]::Find($WindowPid) }
    if ($handle -ne [IntPtr]::Zero) {break}
    $app.Refresh()
    if ($app.HasExited) {throw 'Window closed'}
    if ($app.MainWindowTitle -like 'Status Monitor · *') {throw 'Desktop startup failed'}
    Start-Sleep -Milliseconds 200
} while ([datetime]::UtcNow -lt $deadline)
if ($handle -eq [IntPtr]::Zero) {throw 'No visible product window owned by the acceptance process'}
$root = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
if ($Action -eq 'export-file') {
    $output = Join-Path $env:RUNNER_TEMP 'desktop-report-export.json'
    if ($Value -ne $output -or (Test-Path -LiteralPath $output)) { throw 'Unexpected export destination' }
    $until = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $state = [ProductWindow]::SaveReport($handle,$WindowPid,$output)
        if ($state -eq 'submitted') { exit 0 }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $until)
    throw "Report Save dialog unavailable ($state)"
}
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
if ($Action -eq 'frame') {
    if (![ProductWindow]::CheckFrame($handle)) { throw 'Caption, Snap hit region or native maximize/restore failed' }
    # Match the owned WinForms button, not a synthetic system title bar or WebView text.
    function Get-CaptionButton([string]$label, [bool]$zoomed) {
        $condition = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,$label)
        $until = [datetime]::UtcNow.AddSeconds(10)
        do {
            foreach ($item in $root.FindAll([Windows.Automation.TreeScope]::Children,$condition)) {
                $info = $item.Current
                if ($info.ClassName -like 'WindowsForms10.BUTTON.*' -and $info.IsEnabled -and
                    $info.NativeWindowHandle -ne 0 -and [ProductWindow]::IsZoomed($handle) -eq $zoomed) {
                    return [IntPtr]$info.NativeWindowHandle
                }
            }
            Start-Sleep -Milliseconds 100
        } while ([datetime]::UtcNow -lt $until)
        throw "Expected caption '$label' and IsZoomed=$zoomed"
    }
    $button = Get-CaptionButton 'Maximize' $false
    foreach ($label in 'Restore','Maximize') {
        if (![ProductWindow]::ClickCaption($handle,$button,$WindowPid)) { throw 'Owned caption button unavailable' }
        if ((Get-CaptionButton $label ($label -eq 'Restore')) -ne $button) { throw 'Caption handle changed' }
    }
    exit 0
}
if ($Action -eq 'size') {
    Write-Output ([ProductWindow]::Dimensions($handle))
    exit 0
}
if ($Action -in 'narrow','restore') {
    if ($Action -eq 'narrow') { $width=680; $height=590 }
    elseif ($Value -match '\A([1-9][0-9]{2,3})x([1-9][0-9]{2,3})\z') {
        $width=[int]$Matches[1]; $height=[int]$Matches[2]
    } else {throw 'Expected the original measured window bounds'}
    if (![ProductWindow]::Size($handle,$width,$height)) { throw 'Windows rejected the window resize' }
    $expected="${width}x${height}"
    $until=[datetime]::UtcNow.AddSeconds(3)
    do {
        $actual=[ProductWindow]::Dimensions($handle)
        if ($actual -eq $expected) { exit 0 }
        Start-Sleep -Milliseconds 100
    } while ([datetime]::UtcNow -lt $until)
    throw "Requested native bounds $expected, observed $actual"
}
if ($Action -eq 'share-first') {
    $type = New-Object System.Windows.Automation.PropertyCondition (
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::CheckBox)
    $boxes = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$type)
    $count = if ($Value -eq 'two') { 2 } else { 1 }
    if ($boxes.Count -lt $count) { throw 'Missing shareable report' }
    for ($index = 0; $index -lt $count; $index++) {
        $boxes[$index].GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle()
    }
    exit 0
}
if ($Action -eq 'setup-language') {
    if (!$setupWindow -or $Value -notin 'zh-CN','ja-JP','en-US') {throw 'Invalid setup language'}
    $index = @('en-US','zh-CN','ja-JP').IndexOf($Value)
    if (![ProductWindow]::SelectLanguage($handle,$WindowPid,$index)) {throw 'Setup language unavailable'}
    # Windows PowerShell 5 reads this script as ANSI on some runners.
    $Value = @('Next',(-join [char[]](0x4e0b,0x4e00,0x6b65)),(-join [char[]](0x6b21,0x3078)))[$index]
    $Action = 'wait'
}
if ($Action -eq 'setup-folder') {
    if (!$setupWindow -or ($Value -ne 'C:\Apps\StatusMonitor' -and $Value -notmatch '^[A-Za-z]:\\StatusMonitor-[a-f0-9]{32}$')) {throw 'Invalid fixture destination'}
    if (![ProductWindow]::SetSetupFolder($handle,$WindowPid,$Value)) {throw 'Setup destination unavailable'}
    exit 0
}
if ($Action -eq 'capture') {
    if ($setupWindow -and [IO.Path]::GetFileName($Value) -eq 'desktop-installer-progress.png') {
        $stage = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,'Installing Status Monitor')
        if (!$root.FindFirst([Windows.Automation.TreeScope]::Descendants,$stage)) {throw 'Expected live installation progress'}
    }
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
            if ($setupWindow) {
                # WinForms exposes the native button handle even on runners without UIA InvokePattern.
                if (![ProductWindow]::ClickSetupStep($handle,[IntPtr]$element.Current.NativeWindowHandle,$WindowPid,$Value)) {
                    throw 'Native setup navigation button unavailable'
                }
            } else {
                # WebView exposes aria-expanded disclosures via ExpandCollapse. A text
                # descendant can share the control's name without supporting Invoke.
                $handled = $false
                foreach ($candidate in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)) {
                    if (!$candidate.Current.IsEnabled) { continue }
                    $pattern = $null
                    if ($candidate.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) {
                        $pattern.Invoke(); $handled = $true; break
                    }
                    if ($Value -eq 'Advanced settings and MCP' -and $candidate.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern,[ref]$pattern)) {
                        if ($pattern.Current.ExpandCollapseState -ne [System.Windows.Automation.ExpandCollapseState]::Expanded) { $pattern.Expand() }
                        $handled = $true; break
                    }
                }
                if (!$handled) { throw "No invokable control named '$Value' in the owned window" }
            }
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
    $expectedTitle = if ($setupWindow) { 'Status Monitor Setup' } else { 'Status Monitor' }
    if ($app.HasExited -or $app.MainWindowTitle -ne $expectedTitle) { throw "Application unavailable: $($app.MainWindowTitle)" }
    Start-Sleep -Milliseconds 300
} while ([datetime]::UtcNow -lt $deadline)
$controls = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
$kinds = $controls | ForEach-Object { $_.Current.ControlType.ProgrammaticName } | Sort-Object -Unique
$known = @('Start test','Running','Test result','Review guidance','Waiting for the one-minute interval','Measurement stages','Refresh','Configure key','Replace key','Client stdio configuration','Operation unavailable. Check your selection and try again.')
$visible = $controls | ForEach-Object { if ($_.Current.Name -in $known) { $_.Current.Name } } | Sort-Object -Unique
throw "Window control '$Value' did not become ready. Known UI labels: $($visible -join ', '). Types: $($kinds -join ', ')"
