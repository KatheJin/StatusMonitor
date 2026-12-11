using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Security.Principal;
using System.Threading.Tasks;
using System.Windows.Forms;

internal partial class Setup
{
    enum Page { Welcome, Destination, Installing, Complete, Installed, Failed, Newer }
    Page page;
    string previous, errorCode;
    readonly Panel pages = new Panel { Dock=DockStyle.Fill, AutoScroll=true };
    readonly FlowLayoutPanel rail = new FlowLayoutPanel { Dock=DockStyle.Fill, FlowDirection=FlowDirection.TopDown, WrapContents=false, Padding=new Padding(18,24,12,8) };
    readonly Label[] steps = new Label[4];
    readonly ProgressBar progress = new ProgressBar { Style=ProgressBarStyle.Marquee, MarqueeAnimationSpeed=35, Height=8, Width=240 };
    readonly CheckBox launch = new CheckBox { AutoSize=true, Checked=false };
    readonly Button leave = new Button { AutoSize=true };
    readonly Button details = new Button { AutoSize=true };
    readonly Label summary = new Label { AutoSize=true };
    readonly FlowLayoutPanel content = new FlowLayoutPanel { Dock=DockStyle.Top, AutoSize=true, FlowDirection=FlowDirection.TopDown, WrapContents=false, Padding=new Padding(24) };

    void BuildWizard()
    {
        var screen=Screen.FromPoint(Cursor.Position).WorkingArea;
        ClientSize=new Size(Math.Min(800,screen.Width-32),Math.Min(500,screen.Height-64));
        MinimumSize=new Size(Math.Min(570,screen.Width),Math.Min(390,screen.Height));
        var grid=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=2,RowCount=2};
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,26));
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,74));
        grid.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        grid.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        Controls.Add(grid);
        grid.Controls.Add(rail,0,0);
        if(!SystemInformation.HighContrast)rail.BackColor=Theme.Ink("nav");
        rail.Controls.Add(new PictureBox {Image=Icon.ToBitmap(),Size=new Size(42,42),SizeMode=PictureBoxSizeMode.Zoom});
        rail.Controls.Add(new Label {Text="Status Monitor",AutoSize=true,Font=new Font(Font,FontStyle.Bold),Margin=new Padding(3,8,0,24)});
        for(int i=0;i<steps.Length;i++){steps[i]=new Label {AutoSize=true,Margin=new Padding(3,6,0,6)};rail.Controls.Add(steps[i]);}
        grid.Controls.Add(pages,1,0);pages.Controls.Add(content);
        languages.DropDownStyle=ComboBoxStyle.DropDownList;
        languages.Items.AddRange(new object[]{"English","简体中文","日本語"});
        languages.SelectedIndex=lang;
        languages.SelectedIndexChanged+=(s,e)=>{lang=languages.SelectedIndex;RenderWizard();};
        title.Font=new Font(Font.FontFamily,19,FontStyle.Bold);title.AutoSize=true;
        title.Margin=new Padding(3,22,3,10);
        note.AutoSize=true;note.Margin=new Padding(3,2,3,14);
        content.Controls.Add(languages);content.Controls.Add(title);content.Controls.Add(note);
        folder.AccessibleName="Installation folder";folder.Width=310;
        previous=Guard.Registered("DisplayVersion");
        folder.Text=(Guard.Registered("InstallLocation")??DefaultPath).TrimEnd('\\');
        browse.AutoSize=true;
        browse.Click+=(s,e)=>{using(var picker=new FolderBrowserDialog()){if(picker.ShowDialog(this)==DialogResult.OK){
            var dir=new DirectoryInfo(picker.SelectedPath);
            folder.Text=dir.Parent==null?Path.Combine(dir.FullName,"StatusMonitor"):dir.FullName;
        }}};
        option.Checked=previous!=null && File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Status Monitor.lnk"));
        option.AutoSize=true;option.FlatStyle=FlatStyle.System;
        content.Controls.Add(folder);content.Controls.Add(browse);content.Controls.Add(option);
        content.Controls.Add(progress);content.Controls.Add(summary);content.Controls.Add(launch);content.Controls.Add(details);
        var footer=new FlowLayoutPanel {Dock=DockStyle.Fill,AutoSize=true,WrapContents=false,FlowDirection=FlowDirection.RightToLeft,Padding=new Padding(12)};
        grid.Controls.Add(footer,0,1);grid.SetColumnSpan(footer,2);
        foreach(var b in new[]{execute,back,leave}){b.AutoSize=true;b.MinimumSize=new Size(86,32);footer.Controls.Add(b);}
        execute.Click+=async(s,e)=>await Advance();
        back.Click+=(s,e)=>{page=Page.Welcome;RenderWizard();};
        leave.Click+=(s,e)=>Close();
        details.Click+=(s,e)=>{
            if(errorCode=="move_required"){
                try {
                    string dir=Guard.Registered("InstallLocation");
                    Guard.ProgramAccess(dir);
                    string maintenance=Path.Combine(dir,"StatusMonitorMaintenance.exe");
                    Guard.NoRedirect(maintenance);
                    Process.Start(new ProcessStartInfo(maintenance,"--uninstall"){UseShellExecute=false,WorkingDirectory=dir}).Dispose();
                    Close();
                } catch { MessageBox.Show(this,T("Open Status Monitor Maintenance from Start.","请从开始菜单打开 Status Monitor Maintenance。","スタートから Status Monitor Maintenance を開いてください。"),Text); }
                return;
            }
            MessageBox.Show(this,Explain(errorCode)+Environment.NewLine+SafeCode(errorCode)+Environment.NewLine+
            T("Windows Installer events: Event Viewer → Windows Logs → Application → MsiInstaller.",
              "Windows Installer 日志：事件查看器 → Windows 日志 → 应用程序 → MsiInstaller。",
              "Windows Installer の記録：イベント ビューアー → Windows ログ → Application → MsiInstaller。"),Text);
        };
        FormClosing+=(s,e)=>{if(working)e.Cancel=true;};
        pages.SizeChanged+=(s,e)=>{var width=Math.Max(180,pages.ClientSize.Width-content.Padding.Horizontal-24);
            title.MaximumSize=note.MaximumSize=summary.MaximumSize=new Size(width,0);
            folder.Width=Math.Min(450,width);};
        Version old;
        page=previous==BuildText?Page.Installed:previous!=null&&(!Version.TryParse(previous,out old)||old>new Version(BuildText))?Page.Newer:Page.Welcome;
        Theme.Apply(this,execute);
        RenderWizard();
    }

    static string SafeCode(string code) {
        return System.Text.RegularExpressions.Regex.IsMatch(code??"", @"\A(?:[a-z_]{2,32}|MSI [0-9]{1,6})\z") ? code : "setup_error";
    }

    void RenderWizard()
    {
        string[] names={T("Welcome","欢迎","ようこそ"),T("Location","安装位置","インストール先"),T("Installation","安装","インストール"),T("Finish","完成","完了")};
        int stage=page==Page.Welcome?0:page==Page.Destination?1:page==Page.Installing||page==Page.Failed?2:3;
        for(int i=0;i<4;i++){
            steps[i].Text=(i+1)+"   "+names[i];
            if(!SystemInformation.HighContrast)steps[i].ForeColor=Theme.Ink(i==stage?"accent":"muted");
        }
        bool choose=page==Page.Destination, done=page==Page.Complete||page==Page.Installed;
        folder.Visible=browse.Visible=option.Visible=choose;
        progress.Visible=page==Page.Installing;
        back.Visible=choose;leave.Visible=page==Page.Welcome||choose||page==Page.Failed||page==Page.Installed;
        leave.Text=T("Exit","退出","終了");back.Text=T("Back","上一步","戻る");browse.Text=T("Choose folder…","选择文件夹…","フォルダーを選択…");
        option.Text=T("Add a desktop shortcut","创建桌面快捷方式","デスクトップにショートカットを作成");
        launch.Text=T("Open Status Monitor","启动 Status Monitor","Status Monitor を起動");
        bool elevated=new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
        launch.Visible=page==Page.Complete&&!elevated;
        summary.Visible=done;summary.Text=done?(Guard.Registered("InstallLocation")??""):"";
        details.Visible=page==Page.Failed;details.Text=errorCode=="move_required"?T("Open uninstall options…","打开卸载选项…","アンインストールの設定を開く…"):T("Error and log location","错误信息与日志位置","エラーとログの場所");
        languages.Enabled=!working;execute.Visible=!working;execute.Text=T("Next","下一步","次へ");
        if(page==Page.Welcome){
            title.Text=T("Welcome to Status Monitor","欢迎使用 Status Monitor","Status Monitor へようこそ");
            note.Text=T("Find out where a connection stops, compare observations and keep your history on this PC.",
                "检测连接在哪个阶段中断，对照不同位置的结果，并在本机保存历史。",
                "接続がどの段階で止まるかを調べ、観測地点ごとの結果を比較できます。履歴はこの PC に保存されます。");
        }else if(choose){
            title.Text=names[1];note.Text=T("Choose a folder on a local fixed drive. To upgrade, keep the current folder. Choosing a new folder opens the steps to move your installation.",
                "选择本地固定磁盘上的目录。沿用原目录可直接升级，选择新目录可查看保留数据的迁移步骤。",
                "固定ドライブのフォルダーを選んでください。現在の場所ではそのまま更新できます。別の場所を選ぶと、データを残して移動する手順が表示されます。");
            execute.Text=previous==null?T("Install","安装","インストール"):T("Upgrade","升级","更新");
        }else if(working){
            title.Text=T("Installing Status Monitor","正在安装 Status Monitor","インストール中");
            note.Text=T("Windows Installer is updating program files and shortcuts. Keep this window open.",
                "Windows Installer 正在更新程序文件和快捷方式，请保持窗口打开。",
                "Windows Installer がファイルとショートカットを更新しています。この画面のままお待ちください。");
        }else if(done){
            title.Text=page==Page.Installed?T("Already installed","已安装此版本","インストール済み"):T("Installation complete","安装完成","インストール完了");
            note.Text=T("Status Monitor is available from Start.","可以从开始菜单打开 Status Monitor。","スタートから Status Monitor を起動できます。");
            execute.Text=page==Page.Installed&&!elevated?launch.Text:names[3];
        }else if(page==Page.Failed){
            title.Text=errorCode=="move_required"?T("Move to another folder","迁移到其他目录","別のフォルダーに移動"):T("Installation stopped","安装已停止","インストールが停止しました");note.Text=Explain(errorCode);
            execute.Text=T("Return to location","重新选择位置","保存先に戻る");
        }else{
            title.Text=T("A newer version is installed","已安装更新的版本","新しいバージョンがインストールされています");
            note.Text=T("Open the installed app from Start.","请从开始菜单打开已安装的软件。","スタートからアプリを開いてください。");execute.Text=leave.Text;
        }
        AcceptButton=execute.Visible?execute:null;
        CancelButton=leave.Visible?leave:null;
    }

    async Task Advance()
    {
        if(working)return;
        if(page==Page.Welcome||page==Page.Failed){if(page==Page.Failed && errorCode=="move_required")folder.Text=(Guard.Registered("InstallLocation")??DefaultPath).TrimEnd('\\');page=Page.Destination;RenderWizard();folder.Focus();return;}
        if(page==Page.Destination){
            string dir=folder.Text;bool shortcut=option.Checked;
            try {
                Guard.NoRedirect(dir);
                if(MoveRequested(dir,Guard.Registered("InstallLocation"))){
                    errorCode="move_required";page=Page.Failed;RenderWizard();details.Focus();return;
                }
            } catch {errorCode="location";page=Page.Failed;RenderWizard();return;}
            working=true;page=Page.Installing;RenderWizard();
            try {await Task.Run(()=>Operate("wizard-install",dir,shortcut,null));page=Page.Complete;}
            catch(Exception e){errorCode=e is UnauthorizedAccessException?"permissions":SafeCode(e.Message);page=Page.Failed;}
            finally{working=false;RenderWizard();execute.Focus();}
            return;
        }
        if(page==Page.Installed||(page==Page.Complete&&launch.Checked)){
            if(!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator)){
                try {
                    string dir=Guard.Registered("InstallLocation");Guard.ProgramAccess(dir);
                    string app=Path.Combine(dir,"StatusMonitor.exe");Guard.NoRedirect(app);
                    Process.Start(new ProcessStartInfo(app){UseShellExecute=false,WorkingDirectory=dir}).Dispose();
                }catch(Exception){MessageBox.Show(this,T("Open Status Monitor from Start.","请从开始菜单启动。","スタートから起動してください。"),Text);}
            }
        }
        Close();
    }
}
