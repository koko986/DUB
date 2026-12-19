using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class DubLauncher {
    [STAThread]
    static void Main() {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, ".venv", "Scripts", "pythonw.exe");
        string script = Path.Combine(root, "dub_desktop.py");
        if (!File.Exists(python) || !File.Exists(script)) {
            MessageBox.Show("Keep Dub.exe in its project folder. Run setup.ps1 -Desktop to install the app.", "Dub", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }
        try {
            ProcessStartInfo info = new ProcessStartInfo(python, "\"" + script + "\"");
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            Process.Start(info);
        } catch (Exception e) {
            MessageBox.Show(e.Message, "Dub", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
