// Hellrider.exe: what the shortcut and the logon task start in an installed
// Hellrider. It reads current.txt beside it (line 1: the version's folder in
// versions\, line 2: the runtime's folder in runtime\) and starts that
// version's tools\boot.pyw with that runtime's pythonw.exe. Nothing else, so
// it hardly ever changes and an update only has to rewrite current.txt.
// C# 5, like app\shell\HellriderWindow.cs.

using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

static class Launcher
{
    [STAThread]
    static int Main(string[] args)
    {
        string home = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        try
        {
            string[] now = File.ReadAllLines(Path.Combine(home, "current.txt"));
            string program = Path.Combine(home, "versions", now[0].Trim());
            string python = Path.Combine(home, "runtime", now[1].Trim(), "pythonw.exe");
            var line = new StringBuilder("\"" + Path.Combine(program, "tools", "boot.pyw") + "\"");
            foreach (string a in args) line.Append(" \"" + a.Replace("\"", "") + "\"");
            var start = new ProcessStartInfo(python, line.ToString());
            start.WorkingDirectory = program;
            start.UseShellExecute = false;
            start.EnvironmentVariables.Remove("PYTHONHOME");
            start.EnvironmentVariables.Remove("PYTHONPATH");
            start.EnvironmentVariables.Remove("__PYVENV_LAUNCHER__");
            Process.Start(start);
            return 0;
        }
        catch (Exception e)
        {
            if (Array.IndexOf(args, "--quiet") < 0)
                MessageBox.Show("Hellrider could not start: " + e.Message +
                    "\n\nRun Hellrider-Setup.exe again. Your voices, sounds and settings stay.", "Hellrider");
            return 1;
        }
    }
}
