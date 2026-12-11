using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

internal partial class Setup : Form
{
    static readonly Version Build = Assembly.GetExecutingAssembly().GetName().Version;
    static readonly bool Bundle = Assembly.GetExecutingAssembly().GetManifestResourceNames().Contains("payload.msi");
    static readonly string DefaultPath = Path.Combine(Guard.Local, "Programs", "StatusMonitor");
    static int lang = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? 1 :
                      CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "ja" ? 2 : 0;
    static string T(string en, string zh, string ja) {return lang == 1 ? zh : lang == 2 ? ja : en;}
    static string BuildText {get{return Build.ToString(3);}}
    readonly ComboBox languages = new ComboBox();
    readonly TextBox folder = new TextBox();
    readonly Label title = new Label(), note = new Label(), result = new Label();
    readonly Button browse = new Button(), execute = new Button(), backup = new Button(), restore = new Button();
    readonly CheckBox option = new CheckBox();
    bool working;
    readonly Button back = new Button { AutoSize=true };

    static string Explain(string code)
    {
        switch (code) {
        case "locked": case "busy": return T("Close Status Monitor, its AI sender and shared MCP sessions, then retry.", "请关闭桌面窗口、AI 发送进程和 MCP 共享会话后重试。", "アプリ、AI 送信処理、MCP セッションを閉じて再試行してください。");
        case "webview": return T("Microsoft Edge WebView2 Runtime is required. Setup stays offline.", "需要 Microsoft Edge WebView2 Runtime。安装程序保持离线。", "Microsoft Edge WebView2 Runtime が必要です。セットアップはオフラインです。");
        case "windows": return T("Windows 11 x64 is required.", "需要 Windows 11 x64。", "Windows 11 x64 が必要です。");
        case "space": return T("Setup requires 320 MiB free on each working drive.", "安装涉及的各个驱动器均需至少 320 MiB 可用空间。", "使用する各ドライブに 320 MiB の空き容量が必要です。");
        case "schema": case "journal": return T("Desktop data is incompatible or needs recovery. Open it with the compatible version first.", "桌面数据版本不兼容或需要恢复。请先使用兼容版本打开。", "データの互換性確認または復旧が必要です。対応するバージョンで開いてください。");
        case "shared": return T("Choose an empty folder on a local drive that other users cannot modify or replace.", "请选择本地磁盘上其他用户无法修改或替换的空文件夹。", "ほかのユーザーが変更・置換できないローカルディスクの空フォルダーを選んでください。");
        case "location": return T("Choose a new, empty local folder. Choose a separate empty folder when moving an installation.", "请选择空的本地文件夹。迁移时选择与旧目录分开的空文件夹。", "空のローカルフォルダーを選択してください。移動する場合は元の場所と別の空フォルダーを指定してください。");
        case "version": return T("A newer version is installed.", "已安装较新版本。", "新しいバージョンがインストールされています。");
        case "permissions": return T("Choose a writable folder. This per-user installer does not install in Windows or Program Files.","请选择可写目录。当前用户安装不支持 Windows 或 Program Files 目录。","書き込み可能なフォルダーを選択してください。ユーザー別のため Windows や Program Files にはインストールできません。");
        case "migration": return T("Windows could not verify the move. Check the installed version and its folder in Settings. To move manually, back up your history, uninstall keeping data, then choose the new folder in Setup.",
            "Windows 未能验证迁移结果。请先在设置中检查已安装版本和目录。手动迁移时，先备份历史，卸载时保留数据，再运行安装程序选择新目录。",
            "移動結果を確認できませんでした。設定でインストール済みのバージョンと場所を確認してください。手動で移動する場合は履歴をバックアップし、データを残してアンインストールしてから、新しい場所にインストールしてください。");
        case "removal": return T("Windows still has a registered installation. Keep your data and check the Windows Installer event log.","Windows 中仍有安装注册信息。请保留数据并查看 Windows Installer 事件日志。","インストール登録が残っています。データを保持し、Windows Installer のイベントログを確認してください。");
        case "MSI 1625": return T("Windows policy blocked this installation. Ask your administrator whether per-user MSI installation is allowed. If your organization permits it, use the portable edition.",
            "Windows 策略阻止了安装。请向管理员确认是否允许当前用户安装 MSI。如果组织允许，可以使用便携版。",
            "Windows のポリシーによりインストールできません。ユーザー別 MSI の利用可否を管理者に確認してください。組織で許可されていればポータブル版も使えます。");
        case "archive": return T("Check backup format, remaining history capacity and pending AI records. For a new profile, open and close the app once.", "请检查备份格式、历史剩余容量及未决 AI 记录。新用户目录请先打开并关闭一次应用。", "バックアップ形式、履歴の空き枠、未確定の AI 記録を確認してください。新規環境ではアプリを一度開いて閉じてください。");
        case "private": return T("Private storage could not be verified. Data was retained.", "无法验证私有目录，数据已保留。", "専用フォルダーを検証できないため、データを保持しました。");
        default: return T("Operation stopped. Check free space, file access and Windows Installer.", "操作已停止。请检查磁盘空间、文件占用和 Windows Installer。", "処理を停止しました。空き容量、ファイル使用状況、Windows Installer を確認してください。");
        }
    }

    Setup()
    {
        Text = Bundle ? "Status Monitor Setup" : "Status Monitor Maintenance";
        AutoScaleMode = AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 10);
        ClientSize = new Size(590, 355); MinimumSize = new Size(550, 390);
        using(var resource=Assembly.GetExecutingAssembly().GetManifestResourceStream("product-icon.ico"))
        using(var artwork=new Icon(resource)) Icon=(Icon)artwork.Clone();
        StartPosition = FormStartPosition.CenterScreen;
        if(Bundle){BuildWizard();return;}
        var panel = new TableLayoutPanel {Dock=DockStyle.Fill, Padding=new Padding(20), ColumnCount=2, RowCount=7};
        panel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100)); panel.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        Controls.Add(panel);
        languages.DropDownStyle = ComboBoxStyle.DropDownList;
        languages.Items.AddRange(new object[]{"English","简体中文","日本語"}); languages.SelectedIndex=lang;
        languages.SelectedIndexChanged += (s,e)=>{lang=languages.SelectedIndex; Translate();};
        title.AutoSize=true; title.Font=new Font(Font.FontFamily,16,FontStyle.Bold);
        var brand=new FlowLayoutPanel {AutoSize=true,WrapContents=false,Margin=new Padding(0,0,0,8)};
        brand.Controls.Add(new PictureBox {Image=Icon.ToBitmap(),SizeMode=PictureBoxSizeMode.Zoom,Size=new Size(34,34),Margin=new Padding(0,0,9,0)});
        brand.Controls.Add(title); panel.Controls.Add(brand,0,0); panel.Controls.Add(languages,1,0);
        note.Dock=DockStyle.Fill; note.AutoSize=true; note.MaximumSize=new Size(520,0);
        panel.Controls.Add(note,0,1); panel.SetColumnSpan(note,2);
        folder.Dock=DockStyle.Fill; folder.Text=(Guard.Registered("InstallLocation") ?? DefaultPath).TrimEnd('\\');
        folder.ReadOnly=!Bundle || Guard.Registered("InstallLocation")!=null;
        panel.Controls.Add(folder,0,2); panel.Controls.Add(browse,1,2);
        browse.Enabled=!folder.ReadOnly; browse.AutoSize=true;
        browse.Click+=(s,e)=>{using(var d=new FolderBrowserDialog()) if(d.ShowDialog(this)==DialogResult.OK) {
                var proposed=new DirectoryInfo(d.SelectedPath);
                folder.Text=proposed.Parent==null || !String.Equals(proposed.Name,"StatusMonitor",StringComparison.OrdinalIgnoreCase) ?
                    Path.Combine(proposed.FullName,"StatusMonitor") : proposed.FullName;
            }};
        if (Bundle && Guard.Registered("ProductCode") != null)
            option.Checked = File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Status Monitor.lnk"));
        option.FlatStyle=FlatStyle.System;
        option.AutoSize=true; panel.Controls.Add(option,0,3); panel.SetColumnSpan(option,2);
        var actions=new FlowLayoutPanel{Dock=DockStyle.Fill,AutoSize=true,WrapContents=true};
        foreach(var button in new[]{execute,backup,restore}) {button.AutoSize=true; actions.Controls.Add(button);}
        panel.Controls.Add(actions,0,4); panel.SetColumnSpan(actions,2);
        result.AutoSize=true; result.MaximumSize=new Size(510,0); panel.Controls.Add(result,0,5); panel.SetColumnSpan(result,2);
        backup.Visible=restore.Visible=!Bundle;
        execute.Click+=async(s,e)=>{
            if(!Bundle && MessageBox.Show(this, option.Checked ?
                T("Permanently delete this app's history, settings, cost records, key, WebView data and MCP grants?",
                  "永久删除此应用的历史、设置、费用记录、密钥、WebView 数据和 MCP 授权？","履歴、設定、費用記録、キー、WebView データ、MCP 許可を完全に削除しますか？"):
                T("Uninstall and keep your private data?","卸载并保留桌面私有数据？","専用データを保持してアンインストールしますか？"),
                Text,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
            await Run(Bundle?"install":"uninstall",null);
        };
        backup.Click+=async(s,e)=>{using(var dialog=new SaveFileDialog{Filter="Status Monitor backup (*.smbackup)|*.smbackup",FileName="StatusMonitor-"+DateTime.Now.ToString("yyyy-MM-dd")+".smbackup"})
            if(dialog.ShowDialog(this)==DialogResult.OK) await Run("backup",dialog.FileName);};
        restore.Click+=async(s,e)=>{using(var dialog=new OpenFileDialog{Filter="Status Monitor backup (*.smbackup)|*.smbackup"})
            if(dialog.ShowDialog(this)==DialogResult.OK && MessageBox.Show(this,T("Merge history and language, and stop sharing all reports?","合并检测历史和语言设置，并停止所有报告共享？","履歴と言語を統合し、すべてのレポート共有を停止しますか？"),Text,MessageBoxButtons.YesNo,
                MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)==DialogResult.Yes) await Run("restore",dialog.FileName);};
        FormClosing+=(s,e)=>{e.Cancel=working;};
        Theme.Apply(this,execute);
        Translate();
    }

    void Translate()
    {
        title.Text=T("Maintenance","应用维护","メンテナンス")+"  "+BuildText;
        note.Text=T("Back up history, language and read-only cost records. Restoring clears report sharing.","备份历史、语言设置和只读费用记录。恢复后会清除报告共享授权。","履歴、言語、読み取り専用の費用記録を保存します。復元時に共有設定は解除されます。");
        folder.ReadOnly=true;browse.Visible=false;
        option.Text=T("Also delete private desktop data","同时删除桌面应用的私有数据","アプリの専用データも削除");
        execute.Text=T("Uninstall…","卸载…","アンインストール…");
        backup.Text=T("New backup…","新建备份…","バックアップ…");restore.Text=T("Restore…","恢复…","復元…");
    }

    async Task Run(string op,string file)
    {
        working=true; Controls[0].Enabled=false;
        string location=folder.Text; bool flag=option.Checked;
        result.Text=T("Working…","处理中…","処理中…");
        try {
            await Task.Run(()=>Operate(op,location,flag,file));
            result.Text=T("Completed.","已完成。","完了しました。");
            if(op=="uninstall"){working=false; Close();}
        } catch(Exception ex){result.Text=Explain(ex.Message);}
        finally{working=false;if(!IsDisposed)Controls[0].Enabled=true;}
    }

    [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiInstallProduct(string package,string command);
    [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiConfigureProductEx(string product,int level,int state,string command);
    [DllImport("msi.dll")] static extern uint MsiSetInternalUI(uint level,IntPtr window);
#if ROLLBACK_REHEARSAL
    [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiEnableLog(uint mode,string path,uint attributes);
#endif
    static string Quote(string text)
    {
        if(text==null || text.Contains("\"") || text.Contains("\0"))throw new IOException("location");
        return "\""+text.TrimEnd('\\')+"\"";
    }

    [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiBeginTransaction(string name,uint attributes,out uint handle,out IntPtr ownerEvent);
    [DllImport("msi.dll")] static extern uint MsiEndTransaction(uint state);
    [DllImport("msi.dll")] static extern uint MsiCloseHandle(uint handle);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
    [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiEnumRelatedProducts(string upgrade,uint reserved,uint index,StringBuilder product);

    static void CheckMsi(uint result)
    {
        if(result!=0)throw new IOException("MSI "+result);
    }

    static bool SameFolder(string a,string b)
    {
        return a!=null && b!=null && Guard.Within(a,b) && Guard.Within(b,a);
    }

    static void RemoveInstalledProduct(string code,string installed)
    {
        var product=new StringBuilder(39);
        for(uint index=0;;index++){
            uint result=MsiEnumRelatedProducts("{CCF47268-C393-4CD4-BE55-85D194778B83}",0,index,product);
            if(result==259)throw new IOException("removal"); // ERROR_NO_MORE_ITEMS
            CheckMsi(result);
            if(String.Equals(product.ToString(),code,StringComparison.OrdinalIgnoreCase))break;
        }
        CheckMsi(MsiConfigureProductEx(code,0,2,"REMOVE=ALL REBOOT=ReallySuppress MSIRESTARTMANAGERCONTROL=Disable INSTALLFOLDER="+Quote(installed)));
        if(Guard.Registered("ProductCode")!=null || File.Exists(Path.Combine(installed,"StatusMonitor.exe")))
            throw new IOException("removal");
    }

    static void MoveInstallation(string code,string installed,string directory,string package,string arguments)
    {
        const uint Rollback=0, Commit=1;
        uint handle;
        IntPtr ownerEvent;
        CheckMsi(MsiBeginTransaction("Status Monitor Desktop migration",0,out handle,out ownerEvent));
        try {
            // Give the cached predecessor MSI its own destination. Its nested major-upgrade
            // removal otherwise has no reliable old directory to use on every client.
            try {
                RemoveInstalledProduct(code,installed);
                CheckMsi(MsiInstallProduct(package,arguments));
                if(!SameFolder(Guard.Registered("InstallLocation"),directory) ||
                   Guard.Registered("DisplayVersion")!=BuildText ||
                   !File.Exists(Path.Combine(directory,"StatusMonitor.exe")) ||
                   !File.Exists(Path.Combine(directory,"StatusMonitorMaintenance.exe")) ||
                   File.Exists(Path.Combine(installed,"StatusMonitor.exe")))
                    throw new IOException("migration");
            } catch {
                CheckMsi(MsiEndTransaction(Rollback));
                throw;
            }
            CheckMsi(MsiEndTransaction(Commit));
        } finally {
            MsiCloseHandle(handle);
            if(ownerEvent!=IntPtr.Zero)CloseHandle(ownerEvent);
        }
    }

    static void Recovery(string op,string file)
    {
        string dir=Guard.Registered("InstallLocation");
        if(dir==null)throw new IOException("archive");
        Guard.Recover(dir,op,file);
    }

    static void Unlocked(string location)
    {
        using(var files=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("program-files.txt"))) {
            string line;
            while((line=files.ReadLine())!=null) {
                if(line.Length<67 || line.Substring(64,2)!="  ")throw new IOException("location");
                var path=Path.GetFullPath(Path.Combine(location,line.Substring(66)));
                Guard.NoRedirect(path);
                if(!Guard.Within(path,location))throw new IOException("location");
                try { if(File.Exists(path))using(File.Open(path,FileMode.Open,FileAccess.Read,FileShare.None)){} }
                catch(IOException){throw new IOException("locked");}
            }
        }
    }

    static void Operate(string op,string dir,bool flag,string file)
    {
        using(var guard=new Guard()) {
            if(op=="backup"||op=="restore"){Guard.DataVersion();Recovery(op,file);return;}
            string code=Guard.Registered("ProductCode");
            MsiSetInternalUI(2,IntPtr.Zero);
            if(op=="uninstall") {
                Guid id;
                if(!Guid.TryParseExact(code,"B",out id))throw new IOException("location");
                string installed = Guard.Registered("InstallLocation");
                Guard.Location(installed,0);
                if(flag){Guard.DataVersion();Guard.PurgeTree(false);Recovery("check-delete",null);}
                RemoveInstalledProduct(code,installed);
                if(flag)Guard.PurgeTree(true);
                return;
            }
            Guard.SystemReady();Guard.DataVersion();Guard.Location(dir,320L*1024*1024);
            Version old;
            if(code!=null && (!Version.TryParse(Guard.Registered("DisplayVersion"),out old) || old>new Version(BuildText)))throw new IOException("version");
            string previousFolder=Guard.Registered("InstallLocation");
            if(code!=null){
                string installed=previousFolder;
                Guard.ProgramAccess(installed);Unlocked(installed);
                if(op=="wizard-install" && Guard.Registered("DisplayVersion")==BuildText)throw new IOException("version");
            }
            using(var payload=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.msi")) {
                if(payload==null)throw new IOException("location");
                // Windows Installer registers the source package name. Recreate that same
                // offline source for repair, including a repair after the first setup exited.
                byte[] hash;
                using (var sha = SHA256.Create()) hash = sha.ComputeHash(payload);
                payload.Position = 0;
                string stage = Path.Combine(Path.GetTempPath(), "StatusMonitor-" + BitConverter.ToString(hash).Replace("-", ""));
                Guard.NoRedirect(stage);
                Directory.CreateDirectory(stage);
                string temp = Path.Combine(stage, "StatusMonitor.msi");
                string writing = Path.Combine(stage, Guid.NewGuid().ToString("N") + ".tmp");
                bool verified = false;
                try {
                    Guard.NoRedirect(temp);
                    if (!File.Exists(temp)) {
                        using (var output=new FileStream(writing,FileMode.CreateNew,FileAccess.Write,FileShare.None)) payload.CopyTo(output);
                        File.Move(writing,temp);
                    }
                    using (var source=File.Open(temp,FileMode.Open,FileAccess.Read,FileShare.Read))
                    using (var sha=SHA256.Create()) {
                        if (!sha.ComputeHash(source).SequenceEqual(hash)) throw new IOException("location");
                        verified = true;
                        string args="REBOOT=ReallySuppress INSTALLFOLDER="+Quote(Path.GetFullPath(dir))+" SMREQUESTEDFOLDER="+Quote(Path.GetFullPath(dir));
                        if (Guard.Registered("DisplayVersion")==BuildText)
                            args+=" REINSTALL=Application REINSTALLMODE=vamus"+(flag?" ADDLOCAL=DesktopLink":" REMOVE=DesktopLink");
                        else args+=" ADDLOCAL="+(flag?"Application,DesktopLink":"Application");
#if ROLLBACK_REHEARSAL
                    if(Environment.GetEnvironmentVariable("GITHUB_ACTIONS")!="true")throw new IOException("location");
                    if(MsiEnableLog(0x1fff,Path.Combine(Environment.GetEnvironmentVariable("RUNNER_TEMP"),"rollback.log"),0)!=0)
                        throw new IOException("fixture");
#endif
                        if(code!=null && !SameFolder(previousFolder,dir)){
                            if(Guard.Registered("DisplayVersion")==BuildText)throw new IOException("location");
                            MoveInstallation(code,previousFolder,dir,temp,args);
                        } else CheckMsi(MsiInstallProduct(temp,args));
                    }
                } finally {
                    File.Delete(writing);
                    if (verified) File.Delete(temp);
                    if (!Directory.EnumerateFileSystemEntries(stage).Any()) Directory.Delete(stage,false);
                }
            }
        }
    }

    static void Detached()
    {
        // Load our maintenance UI into memory, so the installed executable can be removed normally.
        string ps=Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe");
        var info=new ProcessStartInfo(ps,"-NoProfile -NonInteractive -STA -Command "+
            "\"$ErrorActionPreference='Stop'; $a=[Reflection.Assembly]::Load([IO.File]::ReadAllBytes($env:SM_MAINT_IMAGE)); "+
            "$rc=$a.EntryPoint.Invoke($null,(,[string[]]@('--memory-ui'))); exit $rc\"");
        info.EnvironmentVariables["SM_MAINT_IMAGE"]=Assembly.GetExecutingAssembly().Location;
        info.UseShellExecute=false;info.CreateNoWindow=true;
        Process.Start(info).Dispose();
    }

    [STAThread] public static int Main(string[] args)
    {
        try {
            if (Guard.Elevated()) {
                if (args.Length == 0 || args.SequenceEqual(new[]{"--uninstall"}))
                    MessageBox.Show(T("Open Setup or Maintenance from your standard Windows session.",
                        "请在普通用户会话中打开安装或维护程序。", "通常のユーザーセッションでセットアップまたはメンテナンスを開いてください。"), "Status Monitor");
                return 31;
            }
#if ROLLBACK_REHEARSAL
            if(args.Length==2 && args[0]=="--check-space" && Environment.GetEnvironmentVariable("GITHUB_ACTIONS")=="true"){
                Guard.Location(args[1],Int64.MaxValue);
                return 0;
            }
#endif
            if(args.Length>0 && args[0]=="--batch"){
                if(args.Length==4 && args[1]=="install" && Bundle && (args[3]=="desktop"||args[3]=="start"))
                    Operate("install",args[2],args[3]=="desktop",null);
                else if(args.Length==3 && args[1]=="uninstall" && Bundle && (args[2]=="keep"||args[2]=="delete-confirmed"))
                    Operate("uninstall",null,args[2]=="delete-confirmed",null);
                else if(args.Length==3 && (args[1]=="backup"||args[1]=="restore"))Operate(args[1],null,false,args[2]);
                else return 2;
                return 0;
            }
            if(!Bundle && (args.Length==0 || args.SequenceEqual(new[]{"--uninstall"}))){Detached();return 0;}
            if(args.Length!=0 && !args.SequenceEqual(new[]{"--memory-ui"}))return 2;
            Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Setup());return 0;
        }catch(Exception ex){
            string[] reasons={"space","schema","journal","busy","locked","version","location","private","archive","webview","windows","shared"};
            int index=Array.IndexOf(reasons,ex.Message);
            if(index>=0){Console.Error.WriteLine("Maintenance stopped: "+reasons[index]);return 20+index;}
            if(ex.Message.StartsWith("MSI ",StringComparison.Ordinal)){Console.Error.WriteLine(ex.Message);return 40;}
            Console.Error.WriteLine("Maintenance stopped: "+ex.GetType().Name);return 3;
        }
    }
}
