using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed partial class DesktopWindow : Form
{
    const string Title = "Status Monitor";
    static string ProductBuild { get { return typeof(DesktopWindow).Assembly.GetName().Version.ToString(3); } }
    readonly string install = AppDomain.CurrentDomain.BaseDirectory;
    readonly string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    readonly WebView2 browser = new WebView2();
    readonly Label status = new Label();
    readonly string[] grant;
    readonly bool simulate;
    static bool practice;
    readonly Job engineJob = new Job();
    Process engine;
    bool closing, closeReady;
    TaskCompletionSource<bool> browserStopped;
    Uri origin;
    string reason = "data_directory";

    static string Words(string en, string zh, string ja)
    {
        var lang = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
        return lang == "zh" ? zh : lang == "ja" ? ja : en;
    }

    DesktopWindow(string[] reference, bool simulateAi)
    {
        simulate = simulateAi;
        grant = reference;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.Dpi;
        Text = Title;
        StartPosition = FormStartPosition.CenterScreen;
        var workArea = Screen.FromPoint(Cursor.Position).WorkingArea;
        MinimumSize = new Size(Math.Min(650, workArea.Width), Math.Min(460, workArea.Height));
        Size = new Size(Math.Min(1070, workArea.Width), Math.Min(800, workArea.Height));
        status.TextAlign = ContentAlignment.MiddleCenter;
        status.Dock = browser.Dock = DockStyle.Fill;
        status.Font = new Font("Segoe UI", 13);
        status.Text = Words("Opening local diagnostics…", "正在打开本地诊断…", "ローカル診断を開いています…");
        Controls.Add(browser); Controls.Add(status);
        Theme.Apply(this);
        Resize += delegate { UpdateBrowserVisibility(); };
        Shown += async delegate { await Open(); };
        FormClosing += async (sender, e) => {
            // Never veto Windows shutdown or logoff to wait for WebView. OnFormClosed
            // closes the engine pipe. An interrupted exit recovers committed batches.
            if (e.CloseReason == CloseReason.WindowsShutDown || closeReady || browserStopped == null) {
                closing = true;
                return;
            }
            e.Cancel = true;
            if (closing) return;
            closing = true;
            if (e.CloseReason == CloseReason.UserClosing && origin != null && engine != null && !engine.HasExited) {
                bool active = false;
                await commands.WaitAsync();
                try { active = true.Equals(await Pipe(new { action = "monitorActive" })); }
                catch (Exception) { active = true; }
                finally { commands.Release(); }
                if (active && MessageBox.Show(this, Words(
                    "Closing stops monitoring. Minimize to keep it running. Stop and exit?",
                    "关闭会停止监测。最小化可继续监测。确定停止并退出吗？",
                    "閉じると監視が停止します。最小化すると続行できます。停止して終了しますか？"),
                    Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2)
                    != DialogResult.Yes) { closing = false; return; }
                if (!engine.HasExited) {
                    await commands.WaitAsync();
                    try {
                        await Pipe(new { action = "controlDisable" });
                        if (active) await Pipe(new { action = "monitorStop" });
                    }
                    catch (IOException) { }
                    catch (InvalidOperationException) { }
                    finally { commands.Release(); }
                }
            }
            Hide();
            browser.Dispose();
            // Keep the UI message loop alive while the dedicated WebView environment releases its children.
            await Task.WhenAny(browserStopped.Task, Task.Delay(4500));
            closeReady = true;
            BeginInvoke((Action)Close);
        };
    }

    static void CheckLocalDirectory(string dir)
    {
        for (var p = new DirectoryInfo(dir); p != null; p = p.Parent)
            if (p.Exists && (p.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Redirected data directory");
    }

    static bool EnsurePrivateDirectory(string root, SecurityIdentifier user)
    {
        CheckLocalDirectory(root);
        bool fresh = !Directory.Exists(root);
        if (fresh)
        {
            var security = new DirectorySecurity();
            security.SetOwner(user);
            security.SetAccessRuleProtection(true, false);
            security.AddAccessRule(new FileSystemAccessRule(user, FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
            Directory.CreateDirectory(root, security);
        }
        var acl = Directory.GetAccessControl(root);
        if (!acl.AreAccessRulesProtected || !acl.GetOwner(typeof(SecurityIdentifier)).Equals(user))
            throw new IOException("Unexpected data directory owner");
        foreach (FileSystemAccessRule rule in acl.GetAccessRules(true, true, typeof(SecurityIdentifier)))
            if (!rule.IdentityReference.Equals(user) && rule.IdentityReference.Value != "S-1-5-18")
                throw new IOException("Unexpected data directory access");
        return fresh;
    }

    string DataRoot()
    {
        var root = Path.Combine(local, practice ? "StatusMonitor Desktop Practice" : "StatusMonitor Desktop Alpha");
        var user = WindowsIdentity.GetCurrent().User;
        EnsurePrivateDirectory(root, user);
        SetupStore(root, "Monitoring", user, "series.db");
        SetupStore(root, "History", user, "network.db", "network.writer.lock");
        CheckLocalDirectory(Path.Combine(root, "WebView"));
        return root;
    }

    static FileSecurity OwnerRights(SecurityIdentifier user)
    {
        var owner = new FileSecurity();
        owner.SetOwner(user);
        owner.SetAccessRuleProtection(true, false);
        owner.AddAccessRule(new FileSystemAccessRule(user, FileSystemRights.FullControl, AccessControlType.Allow));
        return owner;
    }

    static void SetupStore(string root, string name, SecurityIdentifier user, params string[] files)
    {
        string directory = Path.Combine(root, name);
        if (EnsurePrivateDirectory(directory, user))
        {
            // Elevated runner tokens can default new file ownership to Administrators.
            // Set the creator SID at creation; never re-ACL an existing file or directory.
            foreach (string file in files)
                using (new FileStream(Path.Combine(directory, file), FileMode.CreateNew, FileSystemRights.FullControl,
                    FileShare.None, 4096, FileOptions.None, OwnerRights(user))) {}
        }
    }

    bool SameOrigin(string address)
    {
        Uri uri;
        return Uri.TryCreate(address, UriKind.Absolute, out uri) && uri.Scheme == "http"
            && uri.Host == "127.0.0.1" && uri.Port == origin.Port && uri.UserInfo == "";
    }

    static ProcessStartInfo Runtime(string install, string module)
    {
        var start = new ProcessStartInfo(Path.Combine(install, "runtime", "python.exe"),
            "-I -B -m " + module);
        start.WorkingDirectory = install;
        start.UseShellExecute = false; start.CreateNoWindow = true;
        start.RedirectStandardInput = true; start.RedirectStandardOutput = true;
        start.EnvironmentVariables.Clear();
        foreach (var name in new[] {"SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","PSExecutionPolicyPreference","CI","GITHUB_ACTIONS"})
            if (Environment.GetEnvironmentVariable(name) != null)
                start.EnvironmentVariables[name] = Environment.GetEnvironmentVariable(name);
        start.EnvironmentVariables["LOCALAPPDATA"] = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        start.EnvironmentVariables["STATUS_MONITOR_PRACTICE"] = practice ? "1" : "0";
        foreach (var name in new[] {"APPDATA","SystemDrive","ProgramFiles","PROGRAMDATA","CODEX_HOME"})
            if (Environment.GetEnvironmentVariable(name) != null)
                start.EnvironmentVariables[name] = Environment.GetEnvironmentVariable(name);
        start.EnvironmentVariables["PATH"] = Environment.SystemDirectory;
        return start;
    }

    async Task Open()
    {
        try
        {
            string root = DataRoot();
            try {
                var sid = WindowsIdentity.GetCurrent().User;
                SetupStore(root, simulate ? "Simulation" : "AI", sid, "runs.db", "invoker.writer.lock");
                SetupStore(root, "Credentials", sid);
            } catch (IOException) {} catch (UnauthorizedAccessException) {}
            reason = "starting_engine";
            var start = Runtime(install, "desktop.engine" + (simulate ? " --simulate-ai" : ""));
            engine = Process.Start(start);
            engineJob.Attach(engine);
            var bytes = new byte[32];
            using (var random = RandomNumberGenerator.Create()) random.GetBytes(bytes);
            string token = BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
            engine.StandardInput.WriteLine(token);
            var json = new JavaScriptSerializer().Serialize(grant);
            var escaped = new StringBuilder();
            foreach (char c in json)
                escaped.Append(c > 127 ? "\\u" + ((int)c).ToString("x4") : c.ToString());
            engine.StandardInput.WriteLine(escaped);
            var line = engine.StandardOutput.ReadLineAsync();
            if (await Task.WhenAny(line, Task.Delay(45000)) != line) throw new IOException("Startup timeout");
            int port;
            string response = await line;
            if (response != null && response.StartsWith("ERR ")) reason = response.Substring(4);
            if (!int.TryParse(response, out port) || port <= 0 || port > 65535) throw new IOException("History unavailable");
            origin = new Uri("http://127.0.0.1:" + port + "/");
            if (closing) return;
            var options = new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-component-update --disable-sync --no-first-run");
            options.ExclusiveUserDataFolderAccess = true;
            reason = "webview_runtime";
            CoreWebView2Environment.SetLoaderDllFolderPath(install);
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(root, "WebView"), options);
            await browser.EnsureCoreWebView2Async(env);
            if (closing) return;
            browserStopped = new TaskCompletionSource<bool>();
            env.BrowserProcessExited += (s, e) => browserStopped.TrySetResult(true);
            var core = browser.CoreWebView2;
            UpdateBrowserVisibility();
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.NavigationStarting += (s, e) => { if (!SameOrigin(e.Uri)) e.Cancel = true; };
            core.FrameNavigationStarting += (s, e) => { e.Cancel = true; };
            core.LaunchingExternalUriScheme += (s, e) => { e.Cancel = true; };
            core.NewWindowRequested += (s, e) => { e.Handled = true; };
            core.PermissionRequested += (s, e) => { e.State = CoreWebView2PermissionState.Deny; };
            core.DownloadStarting += (s, e) => { e.Cancel = true; };
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
            core.WebResourceRequested += (s, e) => {
                if (SameOrigin(e.Request.Uri)) e.Request.Headers.SetHeader("X-Status-Window", token);
                else e.Response = env.CreateWebResourceResponse(null, 403, "Local only", "");
            };
            core.WebMessageReceived += (s, e) => {
                if (!SameOrigin(e.Source)) return;
                string report;
                try { report = e.TryGetWebMessageAsString(); } catch (ArgumentException) { return; }
                if (report != null && report.StartsWith("native|", StringComparison.Ordinal)) {
                    // Modal dialogs need their own message loop after the WebView callback returns.
                    BeginInvoke((Action)(async () => { if (!closing) await NativeRequest(report, root, core); }));
                    return;
                }
            };
            core.NavigationCompleted += (s,e) => { if (e.IsSuccess) status.Visible = false; else Failed(); };
            core.ProcessFailed += (s,e) => { if (!closing) Failed(); };
            engine.EnableRaisingEvents = true;
            engine.Exited += (s,e) => { if (!closing && IsHandleCreated) BeginInvoke((Action)Failed); };
            reason = "window_navigation";
            core.Navigate(origin.AbsoluteUri);
        }
        catch (Exception ex) {
            if (!closing) { Failed(); Text += " (" + ex.HResult.ToString("X8") + ")"; }
        }
    }

    void Failed()
    {
        if (closing) return;
        engineJob.Dispose();
        Text = Title + " · " + reason;
        status.Text = Words("Local diagnostics could not open. Close the window and check free space, history access and the Windows WebView2 Runtime. Your history is preserved.",
            "本地诊断无法打开。请关闭窗口，检查可用磁盘空间、历史目录访问权限和 Windows WebView2。已有历史会保留。",
            "診断を開けません。ウィンドウを閉じ、空き容量、履歴のアクセス権、Windows WebView2 を確認してください。履歴は保持されます。");
        status.Visible = true; status.BringToFront();
        switch (reason)
        {
            case "history_locked": status.Text = Words("History is busy. Close other readers and reopen the app.", "历史数据库正忙。请关闭其他读取工具后再打开应用。", "履歴を使用中です。他の閲覧ツールを閉じて再起動してください。"); break;
            case "history_version": status.Text = Words("This history needs a compatible app version. Keep the database and open it with that version.", "此历史需要兼容版本。请保留数据库并使用对应版本打开。", "互換性のあるバージョンで履歴を開いてください。データベースは保管してください。"); break;
            case "history_damaged": status.Text = Words("History failed its integrity check. Preserve the archive and restore a verified backup.", "历史未通过完整性检查。请保留原文件，使用已验证的备份恢复。", "履歴の整合性を確認できません。元ファイルを保管し、確認済みのバックアップを復元してください。"); break;
            case "storage_full": status.Text = Words("Disk space is insufficient. Free space, then reopen the app.", "可用空间不足。请释放磁盘空间后重新打开。", "空き容量が不足しています。容量を確保してから開いてください。"); break;
        }
        Console.Error.WriteLine("Desktop startup status: " + reason);
    }

    bool? lastMinimized;
    void UpdateBrowserVisibility()
    {
        if (closing || browser.IsDisposed || browser.CoreWebView2 == null) return;
        bool minimized = WindowState == FormWindowState.Minimized;
        if (lastMinimized == minimized) return;
        lastMinimized = minimized;
        // Hide only the renderer. Pipe commands and the independently scheduled engine stay live.
        browser.Visible = !minimized;
        try {
            browser.CoreWebView2.MemoryUsageTargetLevel = minimized
                ? CoreWebView2MemoryUsageTargetLevel.Low : CoreWebView2MemoryUsageTargetLevel.Normal;
        }
        catch (NotImplementedException) { } // Older Evergreen runtime
        catch (NotSupportedException) { }
        catch (COMException) { }
        catch (InvalidOperationException) { }
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        closing = true;
        browser.Dispose();
        if (engine != null)
        {
            try { engine.StandardInput.Close(); engine.WaitForExit(1800); } catch (InvalidOperationException) {} catch (IOException) {}
        }
        engineJob.Dispose();
        if (engine != null) engine.Dispose();
        base.OnFormClosed(e);
    }

    static string ExistingBuild()
    {
        // Best-effort, local product metadata only. No window activation or path disclosure.
        using (var current = Process.GetCurrentProcess())
        {
            var instances = Process.GetProcessesByName("StatusMonitor");
            try {
                foreach (var instance in instances) {
                    if (instance.Id == current.Id || instance.SessionId != current.SessionId) continue;
                    string path = Path.GetDirectoryName(instance.MainModule.FileName);
                    if (new DriveInfo(Path.GetPathRoot(path)).DriveType != DriveType.Fixed) continue;
                    CheckLocalDirectory(path);
                    var file = new FileInfo(Path.Combine(path, "version.json"));
                    if (!file.Exists || file.Length > 1024 || (file.Attributes & FileAttributes.ReparsePoint) != 0) continue;
                    var metadata = new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string,object>>(
                        File.ReadAllText(file.FullName));
                    string revision = (string)metadata["source"];
                    Version version;
                    if ((string)metadata["product"] == "Status Monitor Desktop" &&
                        Version.TryParse((string)metadata["version"], out version) &&
                        System.Text.RegularExpressions.Regex.IsMatch(revision, "^[0-9a-f]{40}$"))
                        return version.ToString() + " · " + revision.Substring(0,7);
                }
            } catch (Exception) { /* Collision detection remains authoritative when metadata is unavailable. */ }
            finally { foreach (var instance in instances) instance.Dispose(); }
        }
        return Words("unknown", "无法确认", "不明");
    }

    static string RuntimeMarker(string name)
    {
        string path = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,
            "runtime", "python.exe")).ToLowerInvariant();
        using (var digest = SHA256.Create())
            return name + "." + BitConverter.ToString(digest.ComputeHash(Encoding.UTF8.GetBytes(path)))
                .Replace("-", "").ToLowerInvariant();
    }

    // Only a full desktop of the same build at this path can acknowledge a
    // duplicate launch. A background grant or another copy must never do so.
    static bool OpenDesktop(string marker)
    {
        try {
            using (Mutex.OpenExisting(marker)) { return true; }
        } catch (WaitHandleCannotBeOpenedException) { return false; }
          catch (UnauthorizedAccessException) { return false; }
    }

    [STAThread] static int Main(string[] args)
    {
        bool background = args.Length == 1 && args[0] == "--background-once";
        if (Guard.Elevated()) {
            if (background) return 31;
            MessageBox.Show(Words("Open Status Monitor from Start in your standard Windows session.",
                "请在普通用户会话中从开始菜单打开 Status Monitor。", "通常のユーザーセッションでスタートから Status Monitor を開いてください。"), Title);
            return 31;
        }
        string[] reference = new string[0];
        practice = args.Length == 1 && args[0] == "--practice";
        bool simulate = practice || args.Length == 1 && args[0] == "--simulate-ai";
        if (args.Length == 2 && args[0] == "--reference-pilot") reference = args.Skip(1).ToArray();
        else if (args.Length == 3 && args[0] == "--reference-pair") reference = args.Skip(1).ToArray();
        else if (args.Length != 0 && !simulate && !background) return 2;
        bool first;
        string name = @"Local\StatusMonitor.Desktop.Alpha." + WindowsIdentity.GetCurrent().User.Value;
        if (practice) name += ".Practice";
        using (var mutex = new Mutex(true, name, out first))
        {
            var runtime = RuntimeMarker(name);
            var desktop = runtime + ".Desktop." + ProductBuild;
            if (!first) {
                if (args.Length == 0 && OpenDesktop(desktop)) return 0;
                if (!background) MessageBox.Show(String.Format(Words(
                    "Already running {0}. This copy ({1}) did not open. To switch, finish monitoring, exit the running copy and try again.",
                    "当前运行版本为 {0}。本次打开的 {1} 未启动。如需切换，请等监测结束后退出原程序，再打开此版本。",
                    "起動中のバージョンは {0} です。今回の {1} は起動していません。切り替えるには測定終了後に閉じてから開いてください。"),
                    ExistingBuild(), ProductBuild), Title);
                return 32;
            }
            using (var marker = new Mutex(false, runtime)) {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                if (background) Application.Run(new BackgroundCheck());
                else using (new Mutex(false, desktop)) {
                    Application.Run(new DesktopWindow(reference, simulate));
                }
            }
            mutex.ReleaseMutex();
        }
        if(afterClose!=null) afterClose();
        return background ? Environment.ExitCode : 0;
    }
}
