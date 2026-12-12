using System;
using System.IO;
using System.Drawing;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class Theme
{
    static readonly Dictionary<string,string> palette=Read();
    static Dictionary<string,string> Read() {
        using(var input=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("desktop-theme.json")))
            return new JavaScriptSerializer().Deserialize<Dictionary<string,string>>(input.ReadToEnd());
    }
    internal static Color Ink(string name) {return ColorTranslator.FromHtml(palette[name]);}
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr handle,int attribute,ref int value,int size);
    static void Caption(Form form) {
        if (SystemInformation.HighContrast) return;
        int bg=ColorTranslator.ToWin32(Ink("nav")), fg=ColorTranslator.ToWin32(Ink("ink"));
        DwmSetWindowAttribute(form.Handle,35,ref bg,4);
        DwmSetWindowAttribute(form.Handle,36,ref fg,4);
    }
    internal static void Apply(Form form,Button primary=null) {
        if(SystemInformation.HighContrast) return;
        form.BackColor=Ink("canvas");form.ForeColor=Ink("ink");
        foreach(Control child in form.Controls) Style(child,primary);
        form.HandleCreated+=(s,e)=>Caption(form);
        if(form.IsHandleCreated) Caption(form);
    }
    static void Style(Control item,Button primary) {
        var button=item as Button;
        if(button!=null) {
            button.FlatStyle=FlatStyle.Flat; button.Padding=new Padding(7,2,7,2);
            button.FlatAppearance.BorderColor=Ink(button==primary?"accent":"edge");
            button.BackColor=Ink(button==primary?"accent":"surface");
            button.ForeColor=Ink(button==primary?"surface":"ink");
        }
        foreach(Control child in item.Controls) Style(child,primary);
    }
}
