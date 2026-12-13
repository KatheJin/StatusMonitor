using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

// Keep the native window styles, system menu and sizing frame. Only the top
// client edge moves. WebView2 never owns the caption or receives window commands.
internal sealed partial class DesktopWindow
{
    const int NcCalc = 0x83, NcHit = 0x84;
    bool clientCaption;
    int frameDpi = 96;
    CaptionButton minimize, maximize, dismiss;
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int GetSystemMetricsForDpi(int index, uint dpi);
    [DllImport("user32.dll")] static extern bool IsZoomed(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int cx, int cy, uint flags);

    // Mouse input goes to the host's non-client hit test. The actual buttons
    // retain keyboard focus and their native button actions.
    sealed class CaptionButton : Button
    {
        // Out-of-process UI Automation can use WM_GETTEXT even when WinForms
        // exposes AccessibleName in-process. Keep the icon out of both names.
        public string Glyph;
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.Clear(BackColor);
            TextRenderer.DrawText(e.Graphics, Glyph, Font, ClientRectangle, ForeColor,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
            if (Focused && ShowFocusCues)
                ControlPaint.DrawFocusRectangle(e.Graphics, Rectangle.Inflate(ClientRectangle, -3, -3), ForeColor, BackColor);
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == NcHit) { m.Result = new IntPtr(-1); return; }
            base.WndProc(ref m);
        }
    }

    int Logical(int px) { return (int)Math.Round(px * frameDpi / 96.0); }
    void InitCaption()
    {
        if (SystemInformation.HighContrast) return;
        clientCaption = true;
        SetStyle(ControlStyles.ResizeRedraw | ControlStyles.OptimizedDoubleBuffer, true);
        minimize = AddCaption("\ue921", Words("Minimize", "最小化", "最小化"), delegate { WindowState = FormWindowState.Minimized; });
        maximize = AddCaption("\ue922", Words("Maximize", "最大化", "最大化"), delegate {
            WindowState = WindowState == FormWindowState.Maximized ? FormWindowState.Normal : FormWindowState.Maximized;
        });
        dismiss = AddCaption("\ue8bb", Words("Close", "关闭", "閉じる"), delegate { Close(); });
        HandleCreated += delegate { RefreshFrame(); };
        SizeChanged += delegate { LayoutCaption(); };
        if (IsHandleCreated) RefreshFrame();
        else LayoutCaption();
    }

    void RefreshFrame()
    {
        frameDpi = (int)GetDpiForWindow(Handle);
        SetWindowPos(Handle, IntPtr.Zero, 0, 0, 0, 0, 0x37); // FRAMECHANGED, keep bounds and activation
        LayoutCaption();
    }

    CaptionButton AddCaption(string glyph, string label, EventHandler click)
    {
        var b = new CaptionButton { Glyph = glyph, Text = label, AccessibleName = label,
            Font = new Font("Segoe MDL2 Assets", 10), FlatStyle = FlatStyle.Flat,
            Padding = Padding.Empty, Margin = Padding.Empty, BackColor = Theme.Ink("canvas"), ForeColor = Theme.Ink("ink") };
        b.FlatAppearance.BorderSize = 0;
        b.Click += click;
        Controls.Add(b);
        b.BringToFront();
        return b;
    }

    void LayoutCaption()
    {
        if (dismiss == null) return;
        int height = Logical(40), width = Logical(46);
        Padding = new Padding(0, height, 0, 0);
        int right = ClientSize.Width;
        foreach (var b in new[] { dismiss, maximize, minimize }) {
            right -= width;
            b.SetBounds(right, 0, width, height);
        }
        bool zoom = WindowState == FormWindowState.Maximized;
        maximize.Glyph = zoom ? "\ue923" : "\ue922";
        maximize.Text = maximize.AccessibleName = zoom ? Words("Restore", "还原", "元に戻す") : Words("Maximize", "最大化", "最大化");
        Invalidate(new Rectangle(0, 0, ClientSize.Width, height));
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        if (!clientCaption) return;
        var band = new Rectangle(0, 0, ClientSize.Width, Logical(40));
        using (var canvas = new SolidBrush(Theme.Ink("canvas"))) e.Graphics.FillRectangle(canvas, band);
        bool compact = ClientSize.Width <= Logical(760);
        using (var nav = new SolidBrush(Theme.Ink("nav")))
            e.Graphics.FillRectangle(nav, 0, 0, Logical(compact ? 48 : 190), band.Height);
        if (Icon != null) e.Graphics.DrawIcon(Icon, new Rectangle(Logical(13), Logical(9), Logical(22), Logical(22)));
        if (!compact)
            TextRenderer.DrawText(e.Graphics, Title, SystemFonts.MessageBoxFont,
                new Rectangle(Logical(44), 0, Logical(140), band.Height), Theme.Ink("ink"),
                TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == 0x218) RecordPower(m.WParam.ToInt32());
        if (clientCaption && m.Msg == NcCalc && m.WParam != IntPtr.Zero) {
            int top = Marshal.ReadInt32(m.LParam, 4);
            base.WndProc(ref m);
            // The maximized frame extends beyond the monitor work area.
            int inset = IsZoomed(m.HWnd) ? GetSystemMetricsForDpi(33, (uint)frameDpi) + GetSystemMetricsForDpi(92, (uint)frameDpi) : 0;
            Marshal.WriteInt32(m.LParam, 4, top + inset);
            m.Result = IntPtr.Zero;
            return;
        }
        if (clientCaption && m.Msg == NcHit && dismiss != null) {
            long pos = m.LParam.ToInt64();
            Point p = PointToClient(new Point(unchecked((short)pos), unchecked((short)(pos >> 16))));
            if (p.Y >= 0 && p.Y < Padding.Top && p.X >= 0 && p.X < ClientSize.Width) {
                int hit = 2; // HTCAPTION: drag, double-click, system menu
                if (WindowState != FormWindowState.Maximized && p.Y < Logical(5))
                    hit = p.X < Logical(8) ? 13 : p.X >= ClientSize.Width - Logical(8) ? 14 : 12;
                else if (dismiss.Bounds.Contains(p)) hit = 20;
                else if (maximize.Bounds.Contains(p)) hit = 9; // HTMAXBUTTON: Windows 11 Snap Layouts
                else if (minimize.Bounds.Contains(p)) hit = 8;
                else if (p.X < Logical(40)) hit = 3;
                m.Result = new IntPtr(hit);
                return;
            }
        }
        base.WndProc(ref m);
        if (clientCaption && m.Msg == 0x02e0) {
            frameDpi = (int)GetDpiForWindow(Handle);
            LayoutCaption();
        }
    }
}
