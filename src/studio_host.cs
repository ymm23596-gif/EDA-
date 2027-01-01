// 本机工作台的显示层。仅连接父进程传入的管道，不解析或执行用户的工程任务。
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class StudioHost : Form
{
    private const string Domain = "studio.localhost";
    private const string Home = "https://" + Domain + "/index.html";
    private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
    private readonly StreamReader input = new StreamReader(Console.OpenStandardInput(), Utf8);
    private readonly StreamWriter output = new StreamWriter(Console.OpenStandardOutput(), Utf8)
        { AutoFlush = true, NewLine = "\n" };
    private readonly string source;
    private readonly string local;
    private readonly WebView2 view = new WebView2();
    private readonly bool qa;
    private readonly Queue<string> inbox = new Queue<string>();
    private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 16000000 };
    private bool ready, navigated, busy, stopping, processing;
    private CoreWebView2 web;
    private int result = 72;

    [DllImport("user32.dll")]
    private static extern bool SetProcessDpiAwarenessContext(IntPtr mode);
    [DllImport("user32.dll")]
    private static extern bool SetProcessDPIAware();
    [DllImport("dwmapi.dll")]
    private static extern int DwmSetWindowAttribute(IntPtr window, int key, ref int value, int size);
    [DllImport("user32.dll")]
    private static extern bool DestroyIcon(IntPtr icon);

    private static Icon Logo()
    {
        using (var bitmap = new Bitmap(64, 64))
        using (var g = Graphics.FromImage(bitmap))
        using (var backdrop = new SolidBrush(Color.FromArgb(16, 22, 31)))
        using (var pen = new Pen(Color.FromArgb(88, 227, 192), 3.2f))
        {
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.ScaleTransform(1.6f, 1.6f);
            g.FillEllipse(backdrop, 0, 0, 40, 40);
            pen.LineJoin = System.Drawing.Drawing2D.LineJoin.Round;
            pen.StartCap = pen.EndCap = System.Drawing.Drawing2D.LineCap.Round;
            g.DrawLines(pen, new Point[]{new Point(32,11),new Point(20,4),new Point(6,12),
                new Point(6,28),new Point(20,36),new Point(34,28),new Point(34,22),new Point(20,22),new Point(15,25)});
            g.DrawLines(pen, new Point[]{new Point(30,15),new Point(19,15),new Point(12,19),
                new Point(12,25),new Point(20,30),new Point(27,26)});
            IntPtr icon = bitmap.GetHicon();
            try { return (Icon)Icon.FromHandle(icon).Clone(); }
            finally { DestroyIcon(icon); }
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            try { if (!SetProcessDpiAwarenessContext(new IntPtr(-4))) SetProcessDPIAware(); }
            catch (EntryPointNotFoundException) { SetProcessDPIAware(); }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var form = new StudioHost(args.Length == 1 && args[0] == "--qa"))
            {
                Application.ThreadException += delegate { form.Finish(form.ready ? 73 : 72); };
                Application.Run(form);
                return form.result;
            }
        }
        catch { return 72; }
    }

    private StudioHost(bool testMode)
    {
        qa = testMode;
        source = Path.GetFullPath(Path.Combine(Environment.CurrentDirectory, "src", "studio"));
        local = Directory.GetParent(AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar)).FullName;
        Text = "EDA 智绘大师 · 设计工作台";
        Icon = Logo();
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.None;
        Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
        float dpi;
        using (var screen = Graphics.FromHwnd(IntPtr.Zero)) dpi = screen.DpiX / 96f;
        Size padding = SizeFromClientSize(Size.Empty);
        MinimumSize = new Size(Math.Min((int)(960 * dpi) + padding.Width, area.Width),
                              Math.Min((int)(640 * dpi) + padding.Height, area.Height));
        ClientSize = new Size(Math.Min((int)(1360 * dpi), area.Width - padding.Width - 36),
                              Math.Min((int)(850 * dpi), area.Height - padding.Height - 42));
        BackColor = Color.FromArgb(19, 30, 48);
        view.DefaultBackgroundColor = BackColor;
        view.Dock = DockStyle.Fill;
        Controls.Add(view);
        FormClosing += delegate(object sender, FormClosingEventArgs e)
        {
            if (busy && !stopping && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                MessageBox.Show(this, "正在处理本次操作，请待运行结束后关闭窗口。", Text,
                                MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
        };
        Shown += Start;
    }

    private void Finish(int status)
    {
        if (stopping || IsDisposed) return;
        stopping = true;
        result = status;
        Close();
    }

    private static void EnsureDirectory(string path)
    {
        Directory.CreateDirectory(path);
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("不接受链接目录");
    }

    private async void Start(object sender, EventArgs args)
    {
        try
        {
            if (!File.Exists(Path.Combine(source, "index.html")) ||
                (File.GetAttributes(source) & FileAttributes.ReparsePoint) != 0)
                { Finish(72); return; }
            foreach (var item in new DirectoryInfo(source).GetFileSystemInfos())
                if ((item.Attributes & FileAttributes.ReparsePoint) != 0) { Finish(72); return; }
            var reader = new Thread(ReadInput) { IsBackground = true };
            reader.Start();
            string profile = Path.Combine(local, qa ? "profile-qa" : "profile");
            EnsureDirectory(profile);
            var options = new CoreWebView2EnvironmentOptions();
            options.AdditionalBrowserArguments = "--disable-background-networking --disable-sync --no-first-run";
            var environment = await CoreWebView2Environment.CreateAsync(null, profile, options);
            var controller = environment.CreateCoreWebView2ControllerOptions();
            controller.IsInPrivateModeEnabled = true;
            await view.EnsureCoreWebView2Async(environment, controller);
            web = view.CoreWebView2;
            view.AllowExternalDrop = false;
            var settings = web.Settings;
            settings.IsWebMessageEnabled = true;
            settings.AreHostObjectsAllowed = false;
            settings.AreDevToolsEnabled = false;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreDefaultScriptDialogsEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.IsSwipeNavigationEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsGeneralAutofillEnabled = false;
            settings.IsPasswordAutosaveEnabled = false;
            settings.IsZoomControlEnabled = false;
            web.SetVirtualHostNameToFolderMapping(Domain, source, CoreWebView2HostResourceAccessKind.Deny);
            web.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
            web.WebResourceRequested += delegate(object s, CoreWebView2WebResourceRequestedEventArgs e)
            {
                if (!e.Request.Uri.StartsWith("https://" + Domain + "/", StringComparison.Ordinal)
                    || e.Request.Method != "GET")
                    e.Response = environment.CreateWebResourceResponse(null, 403, "Denied", "");
            };
            web.NavigationStarting += delegate(object s, CoreWebView2NavigationStartingEventArgs e)
            {
                if (navigated || e.Uri != Home) e.Cancel = true;
                else navigated = true;
            };
            web.FrameNavigationStarting += delegate(object s, CoreWebView2NavigationStartingEventArgs e)
                { e.Cancel = true; };
            web.PermissionRequested += delegate(object s, CoreWebView2PermissionRequestedEventArgs e)
                { e.State = CoreWebView2PermissionState.Deny; };
            web.NewWindowRequested += delegate(object s, CoreWebView2NewWindowRequestedEventArgs e)
                { e.Handled = true; };
            web.DownloadStarting += delegate(object s, CoreWebView2DownloadStartingEventArgs e)
                { e.Cancel = true; e.Handled = true; };
            web.LaunchingExternalUriScheme += delegate(object s, CoreWebView2LaunchingExternalUriSchemeEventArgs e)
                { e.Cancel = true; };
            web.ProcessFailed += delegate(object s, CoreWebView2ProcessFailedEventArgs e)
            {
                if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                    e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
                    Finish(ready ? 73 : 72);
            };
            web.WebMessageReceived += delegate(object s, CoreWebView2WebMessageReceivedEventArgs e)
            {
                if (web.Source != Home || e.Source != Home) return;
                string wire = e.WebMessageAsJson;
                if (wire.StartsWith("{", StringComparison.Ordinal) && wire.Length < 8000000 &&
                    wire.IndexOf('\n') < 0 && wire.IndexOf('\r') < 0) Send(wire);
            };
            web.NavigationCompleted += delegate(object s, CoreWebView2NavigationCompletedEventArgs e)
            {
                if (ready) return;
                if (!e.IsSuccess || web.Source != Home) { Finish(72); return; }
                ready = true;
                result = 0;
                Drain();
            };
            web.Navigate(Home);
        }
        catch { Finish(72); }
    }

    private void Send(string wire)
    {
        try { output.WriteLine(wire); }
        catch (IOException) { Finish(0); }
    }

    private void ReadInput()
    {
        try
        {
            while (true)
            {
                string wire = input.ReadLine();
                if (wire == null) break;
                BeginInvoke((Action)delegate { inbox.Enqueue(wire); Drain(); });
            }
        }
        catch (IOException) { }
        catch (InvalidOperationException) { return; }
        try { BeginInvoke((Action)delegate { Finish(0); }); }
        catch (InvalidOperationException) { }
    }

    private async void Drain()
    {
        if (!ready || processing || stopping) return;
        processing = true;
        try
        {
            while (inbox.Count != 0 && !stopping)
            {
                string wire = inbox.Dequeue();
                if (wire.StartsWith("{\"type\":\"busy\"", StringComparison.Ordinal) ||
                    wire.StartsWith("{\"type\":\"chrome\"", StringComparison.Ordinal) ||
                    (qa && wire.StartsWith("{\"type\":\"qa\"", StringComparison.Ordinal)))
                {
                    var packet = json.DeserializeObject(wire) as Dictionary<string, object>;
                    object command, value;
                    if (packet != null && packet.TryGetValue("type", out command))
                    {
                        if (qa && (command as string) == "qa") { await Inspect(packet); continue; }
                        if ((command as string) == "chrome" && packet.TryGetValue("light", out value) && value is bool)
                        {
                            int dark = (bool)value ? 0 : 1;
                            try { DwmSetWindowAttribute(Handle, 20, ref dark, 4); }
                            catch (DllNotFoundException) { }
                            catch (EntryPointNotFoundException) { }
                            continue;
                        }
                        if ((command as string) == "busy" && packet.TryGetValue("value", out value) && value is bool)
                            busy = (bool)value;
                    }
                }
                if (web.Source == Home) web.PostWebMessageAsJson(wire);
            }
        }
        catch { Finish(73); }
        finally { processing = false; }
    }

    // Only the parent stdin channel in an explicitly started QA process can reach this branch.
    private async Task Inspect(Dictionary<string, object> packet)
    {
        object id, code, name, width, height;
        if (!qa || !packet.TryGetValue("id", out id) || !(id is int)) return;
        string value = "false";
        try
        {
            if (packet.TryGetValue("eval", out code) && code is string)
                value = await web.ExecuteScriptAsync((string)code);
            else if (packet.TryGetValue("width", out width) && packet.TryGetValue("height", out height)
                     && width is int && height is int && (int)width >= 960 && (int)width <= 3840
                     && (int)height >= 640 && (int)height <= 2160)
            {
                Rectangle bounds = Screen.FromControl(this).WorkingArea;
                float scale;
                using (Graphics g = CreateGraphics()) scale = g.DpiX / 96f;
                Size size = SizeFromClientSize(new Size((int)Math.Round((int)width * scale),
                                                        (int)Math.Round((int)height * scale)));
                if (size.Width <= bounds.Width && size.Height <= bounds.Height)
                {
                    SetBounds(bounds.Left + (bounds.Width - size.Width) / 2,
                              bounds.Top + (bounds.Height - size.Height) / 2, size.Width, size.Height);
                    value = "true";
                }
            }
            else if (packet.TryGetValue("snapshot", out name) && name is string &&
                     Regex.IsMatch((string)name, @"\A[a-zA-Z0-9-]{1,64}\z"))
            {
                string folder = Path.Combine(local, "qa");
                EnsureDirectory(folder);
                string file = Path.Combine(folder, name + ".png");
                using (var buffer = new MemoryStream())
                {
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, buffer);
                    var temporary = Path.Combine(folder, Guid.NewGuid().ToString("N") + ".tmp");
                    using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write))
                        buffer.WriteTo(stream);
                    if (File.Exists(file)) File.Replace(temporary, file, null);
                    else File.Move(temporary, file);
                }
                value = "true";
            }
        }
        catch { value = "false"; }
        Send("{\"id\":" + id + ",\"qa\":" + value + "}");
    }
}
