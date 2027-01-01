using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;

internal static class Launcher {
    [STAThread]
    static int Main() {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string local = Path.Combine(root, ".local", "desktop");
        string python = Path.Combine(local, "runtime", "pythonw.exe");
        string main = Path.Combine(root, "src", "eda_desktop.py");
        try {
            if (!File.Exists(main) || !File.Exists(python)) throw new FileNotFoundException();
            var info = new ProcessStartInfo(python, "-I -B -X utf8 \"" + main + "\"");
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.EnvironmentVariables["TEMP"] = info.EnvironmentVariables["TMP"] = Path.Combine(local, "tmp");
            using (Process running = Process.Start(info)) {
                running.WaitForExit();
                if (running.ExitCode == 0) return 0;
            }
        }
        catch (Exception) { }
        MessageBox.Show("请保留完整仓库与本地运行时。可通过 Start-EDA.cmd 或使用说明中的命令诊断。", "EDA 智绘大师");
        return 1;
    }
}
