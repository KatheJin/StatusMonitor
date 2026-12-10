# Only drive the native dialog of the disposable acceptance process. Never read edit text.
param([int]$WindowPid,[ValidateSet('save','replace','forget')][string]$Operation)
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true'){throw 'Disposable runner required'}
$app=Get-Process -Id $WindowPid
if($app.ProcessName -ne 'StatusMonitor'){throw 'Unexpected window owner'}
Add-Type @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class CredentialWindow {
    delegate bool Each(IntPtr h, IntPtr ignored);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each f, IntPtr ignored);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h, Each f, IntPtr ignored);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint id);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder s,int n);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder s,int n);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, uint relation);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h,uint message,IntPtr w,string text);
    [DllImport("user32.dll",EntryPoint="SendMessageW",CharSet=CharSet.Unicode)] static extern IntPtr ButtonText(IntPtr h,uint message,IntPtr size,StringBuilder text);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,uint msg,IntPtr w,IntPtr l);
    static string Class(IntPtr h) { var s=new StringBuilder(120); GetClassName(h,s,120); return s.ToString(); }
    static string Caption(IntPtr h) { var s=new StringBuilder(120); GetWindowText(h,s,120); return s.ToString(); }
    public static bool Apply(int pid,string op) {
        bool done=false;
        EnumWindows((h,x)=>{
            uint owner; GetWindowThreadProcessId(h,out owner);
            if(owner!=pid || !IsWindowVisible(h) || GetWindow(h,4)==IntPtr.Zero) return true;
            bool remove=op=="forget";
            if(remove ? Class(h)!="#32770" : Caption(h)!="OpenAI key") return true;
            IntPtr edit=IntPtr.Zero,button=IntPtr.Zero;
            EnumChildWindows(h,(c,y)=>{
                string cls=Class(c).ToUpperInvariant();
                if(cls.Contains("EDIT") && ((GetWindowLong(c,-16)&0x20)!=0 || SendMessage(c,0xd2,IntPtr.Zero,null)!=IntPtr.Zero)) edit=c;
                if (cls.Contains("BUTTON")) {
                    // Cross-process GetWindowText only guarantees top-level captions. Read button labels only.
                    var label = new StringBuilder(64);
                    ButtonText(c,0x000d,(IntPtr)label.Capacity,label);
                    if (label.ToString().Replace("&","")==(remove?"OK":"Save")) button=c;
                }
                return true;
            },IntPtr.Zero);
            if(button==IntPtr.Zero || (!remove && edit==IntPtr.Zero)) return true;
            if(!remove) SendMessage(edit,0x0c,IntPtr.Zero,"desktop-test-fixture-"+op);
            done=PostMessage(button,0xf5,IntPtr.Zero,IntPtr.Zero); return !done;
        },IntPtr.Zero);
        return done;
    }
    public static string[] Classes(int pid) {
        var names=new List<string>();
        EnumWindows((h,x)=>{uint id;GetWindowThreadProcessId(h,out id);
            if(id==pid && IsWindowVisible(h)) {names.Add(Class(h));EnumChildWindows(h,(c,y)=>{names.Add(Class(c));return true;},IntPtr.Zero);}return true;},IntPtr.Zero);
        return names.ToArray();
    }
}
'@
$until=[DateTime]::UtcNow.AddSeconds(25)
do {
    if([CredentialWindow]::Apply($WindowPid,$Operation)){exit 0}
    Start-Sleep -Milliseconds 200
} while([DateTime]::UtcNow -lt $until)
$types = [CredentialWindow]::Classes($WindowPid) | Sort-Object -Unique
throw "Masked native dialog not ready. Window classes: $($types -join ', ')"
