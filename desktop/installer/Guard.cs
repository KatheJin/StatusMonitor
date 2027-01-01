using System;
using System.Collections.Generic;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

internal sealed class Guard : IDisposable
{
    internal static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    internal static readonly string Data = Path.Combine(Local, "StatusMonitor Desktop Alpha");
    internal const string Arp = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\StatusMonitorDesktop";
    internal static bool Elevated()
    {
        using (var identity = WindowsIdentity.GetCurrent()) {
            if (new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator)) return true;
            int bytes;
            if (!GetTokenInformation(identity.Token, 25, IntPtr.Zero, 0, out bytes) && bytes <= 0) return true;
            IntPtr label = Marshal.AllocHGlobal(bytes);
            try {
                if (!GetTokenInformation(identity.Token, 25, label, bytes, out bytes)) return true;
                var integrity = new SecurityIdentifier(Marshal.ReadIntPtr(label));
                return !integrity.Equals(new SecurityIdentifier("S-1-16-8192")) && !integrity.Equals(new SecurityIdentifier("S-1-16-8448"))
                    && !integrity.Equals(new SecurityIdentifier("S-1-16-4096")) && !integrity.Equals(new SecurityIdentifier("S-1-16-0"));
            } finally { Marshal.FreeHGlobal(label); }
        }
    }
    [DllImport("advapi32.dll", SetLastError=true)]
    static extern bool GetTokenInformation(IntPtr token, int field, IntPtr data, int length, out int required);

    internal static readonly SecurityIdentifier Sid = WindowsIdentity.GetCurrent().User;
    Mutex gate, single;
    bool gateHeld, singleHeld;

    static bool Take(Mutex mutex)
    {
        try { return mutex.WaitOne(0); }
        catch (AbandonedMutexException) { return true; }
    }

    internal Guard()
    {
        string hash;
        using (var sha = SHA256.Create())
            hash = BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(Data))).Replace("-", "").ToLowerInvariant();
        string prefix = @"Global\StatusMonitor.Desktop." + hash;
        try {
            gate = new Mutex(false, prefix + ".Gate");
            gateHeld = Take(gate);
            if (!gateHeld) throw new IOException("busy");
            EventWaitHandle ev;
            if (EventWaitHandle.TryOpenExisting(prefix + ".Active", out ev)) {
                ev.Dispose();
                throw new IOException("busy");
            }
            single = new Mutex(false, @"Local\StatusMonitor.Desktop.Alpha." + Sid.Value);
            singleHeld = Take(single);
            if (!singleHeld) throw new IOException("busy");
            // Earlier portable builds have no activity event. Match their specific entry points.
            using (var query = new ManagementObjectSearcher("SELECT * FROM Win32_Process WHERE Name='python.exe' AND " +
                "(CommandLine LIKE '%-m desktop.mcp%' OR CommandLine LIKE '%-m desktop.sender%' OR CommandLine LIKE '%-m desktop.engine%')"))
            using (var results = query.Get()) {
                foreach (ManagementObject proc in results) using (proc) {
                    using (var owner = proc.InvokeMethod("GetOwnerSid", null, null))
                        if ((uint)owner["ReturnValue"] != 0 || String.Equals((string)owner["Sid"], Sid.Value))
                            throw new IOException("busy");
                }
            }
        } catch { Dispose(); throw; }
    }

    public void Dispose()
    {
        if (single != null) { if (singleHeld) single.ReleaseMutex(); single.Dispose(); single = null; }
        if (gate != null) { if (gateHeld) gate.ReleaseMutex(); gate.Dispose(); gate = null; }
    }

    internal static string Registered(string name)
    {
        using (var key = Registry.CurrentUser.OpenSubKey(Arp))
            return key == null ? null : key.GetValue(name) as string;
    }

    internal static void NoRedirect(string path)
    {
        if (String.IsNullOrWhiteSpace(path) || path.Length < 3 ||
            !((path[0] >= 'A' && path[0] <= 'Z') || (path[0] >= 'a' && path[0] <= 'z')) ||
            path[1] != ':' || (path[2] != Path.DirectorySeparatorChar && path[2] != '/') ||
            path.Substring(2).Contains(":") || path.IndexOf('"') >= 0) throw new IOException("location");
        if (new DriveInfo(Path.GetPathRoot(path)).DriveType != DriveType.Fixed) throw new IOException("location");
        for (var info = new DirectoryInfo(Path.GetFullPath(path)); info != null; info = info.Parent)
            if ((info.Exists || File.Exists(info.FullName)) && (File.GetAttributes(info.FullName) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("location");
    }

    internal static bool Within(string child, string parent)
    {
        string prefix = Path.GetFullPath(parent).TrimEnd('\\') + "\\";
        return (Path.GetFullPath(child).TrimEnd('\\') + "\\").StartsWith(prefix, StringComparison.OrdinalIgnoreCase);
    }

    static void CheckDataRoot()
    {
        NoRedirect(Data);
        if (!Directory.Exists(Data)) return;
        var acl = Directory.GetAccessControl(Data);
        if (!acl.AreAccessRulesProtected || !Sid.Equals(acl.GetOwner(typeof(SecurityIdentifier)))) throw new IOException("private");
        foreach (FileSystemAccessRule rule in acl.GetAccessRules(true, true, typeof(SecurityIdentifier)))
            if (!rule.IdentityReference.Equals(Sid) && rule.IdentityReference.Value != "S-1-5-18") throw new IOException("private");
    }

    static void Header(string sub, string name, uint id, uint version)
    {
        string directory = Path.Combine(Data, sub);
        if (!Directory.Exists(directory)) return;
        string path = Path.Combine(directory, name);
        NoRedirect(path);
        using (var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.None)) {
            var header = new byte[100];
            if (stream.Read(header, 0, header.Length) != 100 ||
                Encoding.ASCII.GetString(header, 0, 16) != "SQLite format 3\0" ||
                NetworkInt(header, 68) != id || NetworkInt(header, 60) != version) throw new IOException("schema");
        }
        if (File.Exists(path + "-journal") || File.Exists(path + "-wal")) throw new IOException("journal");
    }

    static uint NetworkInt(byte[] bytes, int i)
    { return ((uint)bytes[i] << 24) | ((uint)bytes[i+1] << 16) | ((uint)bytes[i+2] << 8) | bytes[i+3]; }

    internal static void DataVersion()
    {
        CheckDataRoot();
        Header("Monitoring", "series.db", 0x534d4354, 1);
        Header("History", "network.db", 0x534d4e44, 1);
        Header("AI", "runs.db", 0x534d4e41, 0);
        Header("Simulation", "runs.db", 0x534d4e41, 0);
    }

    internal static void Recover(string dir,string op,string file)
    {
        if (op!="backup" && op!="restore" && op!="check-delete") throw new IOException("archive");
        if (file!=null && (file.IndexOf('"')>=0 || !file.EndsWith(".smbackup",StringComparison.OrdinalIgnoreCase)))
            throw new IOException("archive");
        ProgramAccess(dir);
        string interpreter=Path.Combine(dir,"runtime","python.exe");
        NoRedirect(interpreter);
        var info=new ProcessStartInfo(interpreter,"-I -B -m desktop.recovery "+op+(file==null?"":" "+("\"" + file + "\"")));
        info.WorkingDirectory=dir; info.UseShellExecute=false; info.CreateNoWindow=true;
        using(var child=Process.Start(info)) {
            if(!child.WaitForExit(90000)){child.Kill();child.WaitForExit();throw new IOException("archive");}
            if(child.ExitCode!=0)throw new IOException("archive");
        }
    }

    static bool Trusted(IdentityReference identity)
    {
        string id = identity.Value;
        return identity.Equals(Sid) || id == "S-1-5-18" || id == "S-1-5-32-544" ||
            id == "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464";
    }

    internal static void ProgramAccess(string path, bool nearest = true)
    {
        NoRedirect(path);
        var folder = new DirectoryInfo(path);
        while (folder != null && !folder.Exists) folder = folder.Parent;
        if (folder == null) throw new IOException("shared");
        for (; folder != null; folder = folder.Parent) {
            var acl = folder.GetAccessControl();
            if (!Trusted(acl.GetOwner(typeof(SecurityIdentifier)))) throw new IOException("shared");
            foreach (FileSystemAccessRule rule in acl.GetAccessRules(true, true, typeof(SecurityIdentifier))) {
                if (rule.AccessControlType != AccessControlType.Allow || Trusted(rule.IdentityReference)) continue;
                bool inheritOnly = (rule.PropagationFlags & PropagationFlags.InheritOnly) != 0;
                // CREATOR OWNER applies only to children created by their owner.
                if (inheritOnly && (rule.IdentityReference.Value == "S-1-3-0" || !nearest)) continue;
                var rights = FileSystemRights.Delete | FileSystemRights.DeleteSubdirectoriesAndFiles |
                    FileSystemRights.ChangePermissions | FileSystemRights.TakeOwnership;
                if (nearest) rights |= FileSystemRights.Write;
                if ((rule.FileSystemRights & rights) != 0) throw new IOException("shared");
            }
            nearest = false;
        }
    }

    static void PrepareNewFolder(DirectoryInfo info)
    {
        if(info.Exists){ProgramAccess(info.FullName);return;}
        var pending=new Stack<DirectoryInfo>();
        var parent=info;
        while(parent!=null && !parent.Exists){pending.Push(parent);parent=parent.Parent;}
        if(parent==null) throw new IOException("location");
        ProgramAccess(parent.FullName,false);
        var acl=new DirectorySecurity();
        acl.SetOwner(Sid);acl.SetAccessRuleProtection(true,false);
        foreach(var owner in new[]{Sid,new SecurityIdentifier("S-1-5-18"),new SecurityIdentifier("S-1-5-32-544")})
            acl.AddAccessRule(new FileSystemAccessRule(owner,FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
        while(pending.Count>0){
            var next=pending.Pop();
            next.Create(acl);
            ProgramAccess(next.FullName);
            if(next.EnumerateFileSystemInfos().Any()) throw new IOException("location");
        }
    }

    internal static void Location(string path, long bytes)
    {
        NoRedirect(path);
        var info = new DirectoryInfo(path);
        if (info.Parent == null || Within(path, Data) || Within(Data, path)) throw new IOException("location");
        string existing = Registered("InstallLocation");
        bool same = existing != null && Within(path,existing) && Within(existing,path);
        if (bytes == 0 && !same) throw new IOException("location");
        if (!same && existing != null && (Within(path,existing) || Within(existing,path))) throw new IOException("location");
        if (info.Exists && info.EnumerateFileSystemInfos().Any() && !same) throw new IOException("location");
        if (bytes > 0) {
            foreach (var special in new[]{Environment.SpecialFolder.Windows,Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86}) {
                string machine=Environment.GetFolderPath(special);
                if (machine.Length>0 && Within(path,machine)) throw new IOException("permissions");
            }
        }
        foreach (var dir in new[]{path, Path.GetTempPath(), Local}) {
            var drive = new DriveInfo(Path.GetPathRoot(dir));
            if (drive.DriveType != DriveType.Fixed || drive.AvailableFreeSpace < bytes) throw new IOException("space");
        }
        if (bytes > 0) PrepareNewFolder(info);
        else ProgramAccess(info.FullName);
    }

    [StructLayout(LayoutKind.Sequential)]
    struct CpuInfo {
        public ushort Architecture, Reserved;
        public uint PageSize;
        public IntPtr MinAddress, MaxAddress, ActiveMask;
        public uint Processors, Type, AllocationGranularity;
        public ushort Level, Revision;
    }
    [DllImport("kernel32.dll")] static extern void GetNativeSystemInfo(out CpuInfo info);

    internal static void SystemReady()
    {
        using (var os = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion")) {
            int build;
            CpuInfo cpu; GetNativeSystemInfo(out cpu);
            if (cpu.Architecture != 9 || !Environment.Is64BitProcess || !Int32.TryParse(os.GetValue("CurrentBuildNumber") as string, out build) ||
                build < 22000) throw new IOException("windows");
        }
        const string client = @"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        foreach (var hive in new[]{RegistryHive.CurrentUser, RegistryHive.LocalMachine})
            using (var baseKey = RegistryKey.OpenBaseKey(hive, hive == RegistryHive.LocalMachine ? RegistryView.Registry32 : RegistryView.Default))
            using (var key = baseKey.OpenSubKey(client)) {
                Version v;
                if (key != null && Version.TryParse(key.GetValue("pv") as string, out v) && v > new Version(0,0,0,0)) return;
            }
        throw new IOException("webview");
    }

    // Never accept a purge path from UI, arguments, registry or archive contents.
    internal static void PurgeTree(bool remove)
    {
        CheckDataRoot();
        if (!Directory.Exists(Data)) return;
        Header("BackgroundChecks", "series.db", 0x534d4354, 1);
        var known = new HashSet<string>{"Monitoring","History","AI","Simulation","Credentials","WebView",
                                        "Assistant","BackgroundChecks"};
        var root = new DirectoryInfo(Data);
        foreach (var entry in root.GetFileSystemInfos()) {
            if (!known.Contains(entry.Name) || !(entry is DirectoryInfo)) throw new IOException("private");
            if (entry.Name == "Assistant") {
                // The external client's configuration and backups are outside this tree.
                NoRedirect(entry.FullName);
                foreach (var child in ((DirectoryInfo)entry).GetFileSystemInfos()) {
                    if (child.Name == "registration" && child is FileInfo) continue;
                    if (child.Name == "Empty" && child is DirectoryInfo) {
                        NoRedirect(child.FullName);
                        if (!((DirectoryInfo)child).EnumerateFileSystemInfos().Any()) continue;
                    }
                    throw new IOException("private");
                }
            } else if (entry.Name != "WebView") {
                string[] allowed = entry.Name == "Monitoring" || entry.Name == "BackgroundChecks" ? new[]{"series.db"} :
                    entry.Name == "History" ? new[]{"network.db","network.writer.lock"} :
                    entry.Name == "Credentials" ? new[]{"openai.dpapi","openai.new"} : new[]{"runs.db","invoker.writer.lock"};
                if (((DirectoryInfo)entry).GetFileSystemInfos().Any(x=>x is DirectoryInfo || !allowed.Contains(x.Name)))
                    throw new IOException("private");
            }
            Walk((DirectoryInfo)entry, false);
        }
        if (remove) {
            foreach (var child in root.GetDirectories()) Walk(child, true);
            root.Delete(false);
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    struct FileInfoNative {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Modified;
        public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern SafeFileHandle CreateFile(string path,uint access,uint sharing,IntPtr acl,uint mode,uint flags,IntPtr template);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetFileInformationByHandle(SafeFileHandle handle,out FileInfoNative info);

    static void CheckRemovable(FileSystemInfo item)
    {
        // Query metadata and DELETE access only. The credential contents are never opened for reading.
        if ((item.Attributes & FileAttributes.ReadOnly) != 0) throw new IOException("private");
        using (var handle=CreateFile(item.FullName,0x10000,7,IntPtr.Zero,3,0x00200000,IntPtr.Zero)) {
            FileInfoNative info;
            if (handle.IsInvalid || !GetFileInformationByHandle(handle,out info) || info.Links != 1 ||
                (info.Attributes & (uint)FileAttributes.ReparsePoint) != 0) throw new IOException("private");
        }
    }

    static void Walk(DirectoryInfo folder, bool remove)
    {
        NoRedirect(folder.FullName);
        foreach (var item in folder.GetFileSystemInfos()) {
            if ((item.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("private");
            var dir = item as DirectoryInfo;
            if (dir != null) Walk(dir, remove);
            else { CheckRemovable(item); if (remove) item.Delete(); }
        }
        if (remove) folder.Delete(false);
    }
}
