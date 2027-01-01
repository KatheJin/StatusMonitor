using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Security.Principal;
using System.Windows.Forms;

internal sealed partial class DesktopWindow
{
    // A visible taskbar entry lets the operator cancel with Close. Never restore or
    // activate a window for a request, a failure, a power event or a completed job.
    sealed class BackgroundCheck : Form
    {
        readonly Job job = new Job();
        readonly Label detail = new Label();
        Process worker;
        bool stopping;

        protected override bool ShowWithoutActivation { get { return true; } }

        public BackgroundCheck()
        {
            Text = Title + " · " + ProductBuild;
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            WindowState = FormWindowState.Minimized;
            ClientSize = new Size(520, 165);
            Font = new Font("Segoe UI", 11);
            detail.TextAlign = ContentAlignment.MiddleCenter;
            detail.Dock = DockStyle.Fill;
            detail.Text = Words("Preparing…","准备中…","準備中…");
            var cancel = new Button { Dock = DockStyle.Bottom, Height = 44,
                Text = Words("Stop and exit","停止并退出","停止して終了") };
            cancel.Click += (s,e) => Close();
            Controls.Add(detail);
            Controls.Add(cancel);
            Shown += async delegate {
                try {
                    var sid = WindowsIdentity.GetCurrent().User;
                    string root = Path.Combine(Environment.GetFolderPath(
                        Environment.SpecialFolder.LocalApplicationData), "StatusMonitor Desktop Alpha");
                    EnsurePrivateDirectory(root, sid);
                    SetupStore(root, "BackgroundChecks", sid, "series.db");
                    var start = Runtime(AppDomain.CurrentDomain.BaseDirectory, "desktop.assistant_background");
                    worker = Process.Start(start);
                    job.Attach(worker);
                    while (!stopping) {
                        string state = await worker.StandardOutput.ReadLineAsync();
                        if (state == null) break;
                        detail.Text = state == "checking" ?
                            Words("Checking for one minute…", "正在检测 1 分钟…", "1 分間の測定中…") :
                            state == "ended" ?
                            Words("Check ended. This window closes in two minutes.",
                                "检测已结束，两分钟内可读取结果，随后自动退出。", "測定終了。2 分後に自動終了します。") :
                            Words("One check within five minutes. The router and two standard destinations. "
                                + "Close to cancel. Results stay separate from regular history.",
                                "5 分钟内允许一次检测，目标为路由器和两个常用检测点。关闭即可撤销。本次结果单独保存。",
                                "5 分以内に 1 回、ルーターと標準の 2 か所を測定できます。閉じると取消。結果は別に保存します。");
                    }
                    if (!stopping) {
                        worker.WaitForExit();
                        Environment.ExitCode = worker.ExitCode;
                    }
                } catch (Exception) { if (!stopping) Environment.ExitCode = 43; }
                if (!stopping) Close();
            };
        }

        protected override void WndProc(ref Message message)
        {
            if (message.Msg == 0x218 && worker != null && !stopping) {
                int change = message.WParam.ToInt32();
                if (change == 4 || change == 7 || change == 18) {
                    try { worker.StandardInput.WriteLine(change == 4 ? "suspend" : "resume"); }
                    catch (IOException) {}
                    catch (InvalidOperationException) {}
                }
            }
            base.WndProc(ref message);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            stopping = true;
            if (worker != null) {
                try { worker.StandardInput.Close(); worker.WaitForExit(1800); }
                catch (IOException) {} catch (InvalidOperationException) {}
                worker.Dispose();
            }
            job.Dispose();
            base.OnFormClosed(e);
        }
    }
}
