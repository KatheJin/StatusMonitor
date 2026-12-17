using System.Windows.Forms;

// Windows owns the entire non-client area, hit testing, Snap and per-monitor DPI.
// Window commands must never act on the sampling engine.
internal sealed partial class DesktopWindow
{
    protected override void WndProc(ref Message message)
    {
        if (message.Msg == 0x218) RecordPower(message.WParam.ToInt32());
        base.WndProc(ref message);
    }
}
