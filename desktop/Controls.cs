using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

internal sealed partial class DesktopWindow
{
    readonly SemaphoreSlim commands = new SemaphoreSlim(1,1);
    readonly JavaScriptSerializer codec = new JavaScriptSerializer();

    static string Localized(string lang, string en, string zh, string ja)
    {
        return lang == "zh-CN" ? zh : lang == "ja-JP" ? ja : en;
    }

    static Action afterClose;
    bool InstalledHere()
    {
        var registered=Guard.Registered("InstallLocation");
        return registered!=null && String.Equals(Path.GetFullPath(registered).TrimEnd('\\'),
            Path.GetFullPath(install).TrimEnd('\\'),StringComparison.OrdinalIgnoreCase)
            && File.Exists(Path.Combine(install,"StatusMonitorMaintenance.exe"));
    }

    object Manage(string action,string lang)
    {
        string file=null;
        if (action=="backup" || action=="restore") {
            using (FileDialog picker=action=="backup" ? (FileDialog)new SaveFileDialog {OverwritePrompt=false} : new OpenFileDialog()) {
                picker.Filter="Status Monitor (*.smbackup)|*.smbackup";
                if (picker.ShowDialog(this)!=DialogResult.OK) return new {cancelled=true};
                file=picker.FileName;
            }
        } else if (!InstalledHere()) throw new IOException();
        var question=action=="restore" ? Localized(lang,
            "Close this window, merge the selected backup and revoke all report sharing?",
            "关闭窗口、合并所选备份并撤销所有报告共享？","ウィンドウを閉じ、選択したバックアップを統合し、共有をすべて解除しますか？") :
            Localized(lang,"Close the diagnostic window to continue with maintenance?",
            "关闭诊断窗口并继续维护？","診断ウィンドウを閉じてメンテナンスを続けますか？");
        if (MessageBox.Show(this,question,Title,MessageBoxButtons.YesNo,MessageBoxIcon.Question,
                            MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return new {cancelled=true};
        afterClose=()=>{
            try {
                if (file!=null) {
                    using (var guard=new Guard()) {Guard.DataVersion(); Guard.Recover(install,action,file);}
                    MessageBox.Show(Localized(lang,"Completed.","已完成。","完了しました。"),Title);
                } else {
                    if (!InstalledHere()) throw new IOException();
                    Guard.ProgramAccess(install);
                    var image=Path.Combine(install,"StatusMonitorMaintenance.exe");
                    Guard.NoRedirect(image);
                    System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(image,
                        action=="uninstall"?"--uninstall":"") {UseShellExecute=false});
                }
            } catch(Exception) {
                MessageBox.Show(Localized(lang,"Maintenance stopped. Close other app or MCP sessions and check the selected file and folder.",
                    "维护已停止。请关闭其他应用或 MCP 会话，并检查选择的文件和目录。",
                    "処理を中止しました。ほかのアプリや MCP セッションを閉じ、ファイルとフォルダーを確認してください。"),Title);
            }
        };
        BeginInvoke((Action)Close);
        return new {closing=true};
    }

    object KeyDialog(string lang, string root, bool forget)
    {
        var user = WindowsIdentity.GetCurrent().User;
        var directory = Path.Combine(root, "Credentials");
        EnsurePrivateDirectory(directory, user);
        var target = Path.Combine(directory, "openai.dpapi");
        CheckLocalDirectory(target);
        if (File.Exists(target) && (File.GetAttributes(target) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Redirected file");
        if (forget) {
            if (MessageBox.Show(this, Localized(lang,"Remove the saved OpenAI key from this device?","删除此设备保存的 OpenAI 密钥？","この端末に保存した OpenAI キーを削除しますか？"),
                Title, MessageBoxButtons.OKCancel) != DialogResult.OK) return new { cancelled=true };
            // An interrupted replacement can leave a second DPAPI-encrypted copy.
            File.Delete(Path.Combine(directory, "openai.new"));
            File.Delete(target);
            return new { saved=true };
        }
        using (var dialog = new Form {Text=Localized(lang,"OpenAI key","OpenAI 密钥","OpenAI キー"),
                   FormBorderStyle=FormBorderStyle.FixedDialog, StartPosition=FormStartPosition.CenterParent,
                   ClientSize=new Size(400,122), MaximizeBox=false, MinimizeBox=false, ShowInTaskbar=false, AutoScaleMode=AutoScaleMode.Dpi})
        using (var input = new TextBox {UseSystemPasswordChar=true, MaxLength=512, Left=16, Top=44, Width=368, AccessibleName="OpenAI API key"})
        {
            var hint = new Label {Text=Localized(lang,"Encrypted for your Windows account.","仅供当前 Windows 用户解密。","現在の Windows ユーザー用に暗号化します。"),Left=16,Top=16,AutoSize=true};
            var ok = new Button {Text=Localized(lang,"Save","保存","保存"),Left=310,Top=83,DialogResult=DialogResult.OK};
            var cancel = new Button {Text=Localized(lang,"Cancel","取消","キャンセル"),Left=224,Top=83,DialogResult=DialogResult.Cancel};
            dialog.Controls.AddRange(new Control[]{hint,input,cancel,ok});
            dialog.Icon=Icon; Theme.Apply(dialog,ok);
            dialog.AcceptButton=ok; dialog.CancelButton=cancel; dialog.ActiveControl=input;
            if (dialog.ShowDialog(this)!=DialogResult.OK) return new { cancelled=true };
            if (!Regex.IsMatch(input.Text,@"\A[!-~]{1,512}\z")) throw new ArgumentException();
            var bytes=Encoding.ASCII.GetBytes(input.Text);
            input.Clear();
            byte[] encrypted;
            try { encrypted=ProtectedData.Protect(bytes,null,DataProtectionScope.CurrentUser); }
            finally { Array.Clear(bytes,0,bytes.Length); }
            var tmp=Path.Combine(directory,"openai.new");
            // Only our single-instance native key dialog writes this fixed staging file.
            // A previous interrupted replacement left the old committed key intact.
            if (File.Exists(tmp)) {
                if ((File.GetAttributes(tmp) & FileAttributes.ReparsePoint) != 0) throw new IOException();
                File.Delete(tmp);
            }
            using (var file = new FileStream(tmp,FileMode.CreateNew,FileSystemRights.FullControl,FileShare.None,4096,FileOptions.None,OwnerRights(user))) {
                file.Write(encrypted,0,encrypted.Length); file.Flush(true);
            }
            try { if(File.Exists(target)) File.Replace(tmp,target,null); else File.Move(tmp,target); }
            finally { File.Delete(tmp); }
            return new {saved=true};
        }
    }

    async Task<object> Pipe(object command)
    {
        var raw=codec.Serialize(command);
        var ascii=new StringBuilder();
        foreach(char c in raw) ascii.Append(c>127 ? "\\u"+((int)c).ToString("x4") : c.ToString());
        await engine.StandardInput.WriteLineAsync(ascii.ToString());
        string line=await engine.StandardOutput.ReadLineAsync();
        if(line==null || line.Length>32768) throw new IOException();
        return codec.DeserializeObject(line);
    }

    async void RecordPower(int change)
    {
        if(engine==null || origin==null || closing || (change!=4 && change!=7 && change!=18)) return;
        await commands.WaitAsync();
        try {
            if(!closing) await Pipe(new {action="monitorPower",value=change==4?"suspend":"resume"});
        } catch(Exception) { /* The sampler also detects missed intervals independently. */ }
        finally {commands.Release();}
    }

    async Task NativeRequest(string raw, string root, CoreWebView2 core)
    {
        var parts=raw.Split(new[]{'|'},5);
        if(parts.Length!=5 || raw.Length>2048 || !Regex.IsMatch(parts[2],@"\A[0-9]{1,10}\z")) return;
        var lang=parts[1]; object result=new {error="busy"};
        await commands.WaitAsync();
        try {
            if (closing) return;
            switch(parts[3]) {
                case "info":
                    result=new {installed=InstalledHere(),configured=File.Exists(Path.Combine(root,"Credentials","openai.dpapi")), simulation=simulate,
                        stagedKey=File.Exists(Path.Combine(root,"Credentials","openai.new")),
                        client=new {command=Path.Combine(install,"runtime","python.exe"), args=new[]{"-I","-B","-m","desktop.mcp"}}};
                    break;
                case "key": case "forget":
                    result=KeyDialog(lang,root,parts[3]=="forget"); break;
                case "backup": case "restore": case "maintenance": case "uninstall":
                    result=Manage(parts[3],lang); break;
                case "export":
                    if (!Regex.IsMatch(parts[4], @"\A[0-9a-f]{32}\z")) throw new ArgumentException();
                    using (var dialog = new SaveFileDialog {Filter="JSON (*.json)|*.json", OverwritePrompt=false,
                        FileName="StatusMonitor-report-" + parts[4].Substring(0,8) + ".json",
                        Title=Localized(lang,"Save report to a new local file","保存到新的本地文件","新しいローカルファイルに保存")}) {
                        result=new {cancelled=true};
                        if (dialog.ShowDialog(this)==DialogResult.OK)
                            result=await Pipe(new {action="export",id=parts[4],file=dialog.FileName});
                    }
                    break;
                case "qualityCsv": case "qualityReport": case "qualitySamples":
                    bool csv=parts[3]!="qualityReport";
                    using (var picker = new SaveFileDialog {Filter=csv?"CSV (*.csv)|*.csv":"HTML (*.html)|*.html",
                        OverwritePrompt=false, FileName="Network-quality-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+(csv?".csv":".html"),
                        Title=Localized(lang,"Save evidence to a new local file","保存证据到新的本地文件","新しいローカルファイルに記録を保存")}) {
                        result=new {cancelled=true};
                        if (picker.ShowDialog(this)==DialogResult.OK)
                            result=await Pipe(new {action=parts[3],value=parts[4],language=lang,file=picker.FileName});
                    }
                    break;
                case "assistantArm": case "assistantDisarm":
                case "assistantView": case "assistantConnect": case "assistantDisconnect":
                case "assistantAnalyze": case "assistantCancel": case "assistantApprove": case "assistantDecline":
                case "diagnosisStart": case "diagnosisPoll": case "diagnosisCancel":
                case "historyPreview": case "historyCancel": case "historyEnable": case "historyRevoke": case "historyStatus":
                case "controlView": case "controlEnable": case "controlSelect":
                case "controlApprove": case "controlCancel": case "controlDisable":
                case "qualityTiming": case "monitorStart": case "monitorStop": case "monitorClear":
                case "listNodes": case "saveNode": case "deleteNode": case "testNode": case "compareWebsite":
                    result=await Pipe(new {action=parts[3],value=parts[4]}); break;
                case "share":
                    result=await Pipe(new {action="share",ids=codec.Deserialize<string[]>(parts[4])}); break;
                case "adapters": result=await Pipe(new {action="adapters"}); break;
                case "language": result=await Pipe(new {action="language",language=lang}); break;
                case "pilot": case "pair":
                    using (var folder=new FolderBrowserDialog {ShowNewFolderButton=false,
                        Description=Localized(lang,"Select the saved observation folder","选择已保存的观测目录","保存済みの観測フォルダーを選択")}) {
                        result=new {cancelled=true};
                        if(folder.ShowDialog(this)!=DialogResult.OK) break;
                        string[] paths={folder.SelectedPath};
                        if(parts[3]=="pair") {
                            using(var file=new OpenFileDialog {CheckFileExists=true, Filter="JSON (*.json)|*.json",
                                Title=Localized(lang,"Select the matching policy","选择配套策略文件","対応するポリシーを選択")}) {
                                if(file.ShowDialog(this)!=DialogResult.OK) break;
                                paths=new[]{folder.SelectedPath,file.FileName};
                            }
                        }
                        result=await Pipe(new {action="reference",paths=paths});
                    }
                    break;
                default: result=new {error="unknown_action"}; break;
            }
        } catch(Exception ex) {
            Console.Error.WriteLine("Desktop action unavailable (" + ex.GetType().Name + ")");
            result=new {error="unavailable"};
        }
        finally { commands.Release(); }
        if(!closing) core.PostWebMessageAsJson(codec.Serialize(new {id=parts[2], result=result}));
    }
}
