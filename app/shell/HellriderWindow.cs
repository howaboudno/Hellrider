// Hellrider's window: a small native Windows program around the WebView2 page.
//
// It replaces a window hosted inside the Python process, which drew its own
// title bar and asked Python to start each drag. That chain could lose the
// mouse-up (a move with no button held) and shared a process with the audio
// engine. Here the frame is the operating system's: moving, resizing, Snap and
// Win+arrows never reach any code of ours, and this process knows nothing
// about Python, so nothing that happens to the engine can hold the window.
//
// Hellrider builds this file on first use with the C# compiler that ships
// with Windows (app/window.py), so it stays within C# 5.
//
//   HellriderWindow.exe --url U --state F --data D [--log F] [--reload]
//   HellriderWindow.exe --state F --quit
//   HellriderWindow.exe --library signin|read ...   (see LibraryForm)
//   HellriderWindow.exe --player ...                (see PlayerForm)
//
// One window per state file: a second launch signals the first and leaves.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Program
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern int SetCurrentProcessExplicitAppUserModelID(string id);

    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int pid);

    public static Dictionary<string, string> Options = new Dictionary<string, string>();
    public static string[] Args;

    // "Hellrider Test" for a test version: its own name and its own place on the taskbar
    public static string Name
    {
        get { return Options.ContainsKey("name") ? Options["name"] : "Hellrider"; }
    }

    public static Mutex Lock;

    // FNV-1a: a stable name for this state file, across runs and processes.
    static string Key(string text)
    {
        uint h = 2166136261;
        foreach (char c in text.ToLowerInvariant()) { h ^= c; h *= 16777619; }
        return h.ToString("x8");
    }

    public static EventWaitHandle Signal(string name)
    {
        return new EventWaitHandle(false, EventResetMode.AutoReset,
                                   "Local\\Hellrider.Window." + Key(Options["state"]) + "." + name);
    }

    [STAThread]
    static int Main(string[] args)
    {
        Args = args;
        for (int i = 0; i < args.Length; i++)
        {
            if (!args[i].StartsWith("--")) continue;
            bool value = i + 1 < args.Length && !args[i + 1].StartsWith("--");
            Options[args[i].Substring(2)] = value ? args[++i] : "1";
        }
        if (Options.ContainsKey("library")) return Hosted(new string[] { "data", "out", "script" });
        if (Options.ContainsKey("player")) return Hosted(new string[] { "data", "script" });
        if (args.Length == 0) return StartHellrider();
        if (!Options.ContainsKey("state")) return 64;

        bool first;
        Lock = new Mutex(true, "Local\\Hellrider.Window." + Key(Options["state"]) + ".lock", out first);
        bool quit = Options.ContainsKey("quit");
        if (!first)
        {
            AllowSetForegroundWindow(-1);
            string what = quit ? "quit" : Options.ContainsKey("reload") ? "reload" : "show";
            using (EventWaitHandle e = Signal(what)) e.Set();
            return 0;
        }
        if (quit || !Options.ContainsKey("url") || !Options.ContainsKey("data")) return 0;

        SetCurrentProcessExplicitAppUserModelID(Name.Replace(" ", "") + ".App");
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Shell());
        return 0;
    }

    // Pinned to the taskbar from its window, Windows starts this program with
    // nothing said: then the click means Hellrider itself.
    static int StartHellrider()
    {
        string exe = Installed();
        if (exe == null) return 64;
        Process.Start(exe);
        return 0;
    }

    // Hellrider.exe, which an update leaves where it is; this program sits in
    // versions\<version>\bin. null for a checkout.
    public static string Installed()
    {
        string home = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "..", ".."));
        string exe = Path.Combine(home, "Hellrider.exe");
        return File.Exists(exe) ? exe : null;
    }

    static int Hosted(string[] needs)
    {
        foreach (string need in needs)
            if (!Options.ContainsKey(need)) return 64;
        SetCurrentProcessExplicitAppUserModelID(Name.Replace(" ", "") + ".App");
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (Options.ContainsKey("player")) Application.Run(new PlayerForm());
        else Application.Run(new LibraryForm());
        return Environment.ExitCode;
    }
}

// What Windows pins when this window is pinned to the taskbar: Hellrider.exe.
// Left to itself it pins this very program, whose folder a later update deletes.
static class Identity
{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    struct PropertyKey { public Guid Set; public uint Id; }

    [StructLayout(LayoutKind.Sequential)]
    struct PropVariant { public ushort Type, R1, R2, R3; public IntPtr Value, More; }

    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore
    {
        void GetCount(out uint count);
        void GetAt(uint index, out PropertyKey key);
        void GetValue(ref PropertyKey key, out PropVariant value);
        void SetValue(ref PropertyKey key, ref PropVariant value);
        void Commit();
    }

    [DllImport("shell32.dll", PreserveSig = false)]
    static extern void SHGetPropertyStoreForWindow(IntPtr hwnd, ref Guid iid, out IPropertyStore store);

    const uint COMMAND = 2, ICON = 3, NAME = 4, ID = 5;     // System.AppUserModel.Relaunch*, .ID

    static void Set(IPropertyStore store, uint id, string text)     // null takes it away
    {
        PropertyKey key = new PropertyKey { Set = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), Id = id };
        PropVariant v = new PropVariant();
        if (text != null) { v.Type = 31; v.Value = Marshal.StringToCoTaskMemUni(text); }        // VT_LPWSTR
        try { store.SetValue(ref key, ref v); }
        finally { if (text != null) Marshal.FreeCoTaskMem(v.Value); }
    }

    // on: when the window is made; off: before it goes, as Windows asks
    public static void Tell(IntPtr hwnd, bool on)
    {
        string exe = Program.Installed();
        if (exe == null) return;
        try
        {
            Guid iid = typeof(IPropertyStore).GUID;
            IPropertyStore store;
            SHGetPropertyStoreForWindow(hwnd, ref iid, out store);
            Set(store, COMMAND, on ? "\"" + exe + "\"" : null);
            Set(store, NAME, on ? Program.Name : null);
            Set(store, ICON, on ? exe + ",0" : null);
            Set(store, ID, on ? Program.Name.Replace(" ", "") + ".App" : null);
            store.Commit();
            Marshal.ReleaseComObject(store);
        }
        catch (Exception e) { Shell.Log("taskbar: " + e.Message); }     // the window works without it
    }
}

class Shell : Form
{
    const int WM_SYSCOMMAND = 0x0112;
    const int MF_SEPARATOR = 0x800, MF_CHECKED = 0x8;
    const int CMD_ON_TOP = 0x1000, CMD_RELOAD = 0x1010;     // below 0xF000: ours, not Windows'
    const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20, DWMWA_CAPTION_COLOR = 35;

    [DllImport("user32.dll")] static extern IntPtr GetSystemMenu(IntPtr hwnd, bool revert);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern bool AppendMenu(IntPtr menu, int flags, int id, string text);
    [DllImport("user32.dll")] static extern int CheckMenuItem(IntPtr menu, int id, int flags);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);

    readonly string url = Program.Options["url"];
    readonly string statePath = Program.Options["state"];
    readonly WebView2 view = new WebView2();
    readonly System.Windows.Forms.Timer saveTimer = new System.Windows.Forms.Timer();
    readonly System.Windows.Forms.Timer retryTimer = new System.Windows.Forms.Timer();
    FormWindowState lastState = FormWindowState.Normal;
    bool quitting;

    // the player alone, small and on top of the others: the page asks for it
    static readonly Size FullLeast = new Size(380, 520);
    // ("mini 1"), with a list folded out under it ("mini 2"), or whole again ("mini 0")
    bool mini, miniList, miniUp, miniTop = true, fullTop, fullMaximized;
    Rectangle miniBounds, fullBounds;                       // empty: not known yet
    int miniLow, listHeight, listGiven;                     // folded in; folded out as the user wants it, and as it got

    public Shell()
    {
        Text = Program.Name;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Color.FromArgb(0x0f, 0x11, 0x15);
        MinimumSize = FullLeast;
        StartPosition = FormStartPosition.Manual;
        Restore();

        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = BackColor;
        Controls.Add(view);

        saveTimer.Interval = 800;
        saveTimer.Tick += delegate { saveTimer.Stop(); Save(); };
        retryTimer.Interval = 2000;
        retryTimer.Tick += delegate
        {
            retryTimer.Stop();
            if (view.CoreWebView2 != null) view.CoreWebView2.Navigate(url);
        };
        Move += delegate { Touch(); };
        Resize += delegate
        {
            if (WindowState != FormWindowState.Minimized) lastState = WindowState;
            Touch();
        };
        Load += delegate { Listen(); StartView(); };
    }

    void Touch() { saveTimer.Stop(); saveTimer.Start(); }

    public static void Log(string line)
    {
        string path;
        if (!Program.Options.TryGetValue("log", out path)) return;
        try
        {
            File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + line + "\r\n");
        }
        catch (IOException) { }
    }

    // ---- the frame ----------------------------------------------------

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        Identity.Tell(Handle, true);
        Caption(Color.FromArgb(0x0f, 0x11, 0x15));
        IntPtr menu = GetSystemMenu(Handle, false);
        AppendMenu(menu, MF_SEPARATOR, 0, null);
        AppendMenu(menu, TopMost ? MF_CHECKED : 0, CMD_ON_TOP, "Always on top");
        AppendMenu(menu, 0, CMD_RELOAD, "Reload interface");
    }

    protected override void OnHandleDestroyed(EventArgs e)
    {
        Identity.Tell(Handle, false);
        base.OnHandleDestroyed(e);
    }

    [DllImport("user32.dll")] static extern int GetDpiForWindow(IntPtr hwnd);

    float Scale()
    {
        try { return Math.Max(1f, GetDpiForWindow(Handle) / 96f); }
        catch (EntryPointNotFoundException) { return 1f; }                  // before Windows 10 1607
    }

    void Mini(bool on)
    {
        if (on == mini) return;
        if (on)
        {
            fullMaximized = lastState == FormWindowState.Maximized;
            fullBounds = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
            fullTop = TopMost;
            Rectangle work = Screen.FromHandle(Handle).WorkingArea;
            float s = Scale();
            mini = true;
            WindowState = FormWindowState.Normal;
            MaximizeBox = false;
            MinimumSize = new Size((int)(300 * s), (int)(150 * s));
            if (miniBounds.Width <= 0 || !OnScreen(miniBounds))
            {
                int w = (int)(420 * s), h = (int)(248 * s), gap = (int)(16 * s);
                miniBounds = new Rectangle(work.Right - w - gap, work.Bottom - h - gap, w, h);
            }
            Bounds = miniBounds;
            TopMost = miniTop;
        }
        else
        {
            MiniList(false);
            miniBounds = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
            miniTop = TopMost;
            mini = false;
            WindowState = FormWindowState.Normal;
            MaximizeBox = true;
            MinimumSize = FullLeast;
            Bounds = fullBounds;
            if (fullMaximized) WindowState = FormWindowState.Maximized;
            TopMost = fullTop;
        }
        CheckMenuItem(GetSystemMenu(Handle, false), CMD_ON_TOP, TopMost ? MF_CHECKED : 0);
        Save();
    }

    // The list folds out to where there is room: down from a window in the upper
    // half of the screen, up from one in the lower half.
    void MiniList(bool open)
    {
        if (!mini || open == miniList) return;
        if (WindowState != FormWindowState.Normal) WindowState = FormWindowState.Normal;
        Rectangle r = Bounds;
        if (open)
        {
            Rectangle work = Screen.FromHandle(Handle).WorkingArea;
            miniUp = r.Top + r.Height / 2 > work.Top + work.Height / 2;
            miniLow = r.Height;
            int room = miniUp ? r.Bottom - work.Top : work.Bottom - r.Top;
            int want = listHeight > 0 ? listHeight : (int)(680 * Scale());
            int h = Math.Max(r.Height, Math.Min(want, room));
            miniList = true;
            Bounds = new Rectangle(r.X, miniUp ? r.Bottom - h : r.Y, r.Width, h);
            listGiven = Bounds.Height;
        }
        else
        {
            if (r.Height != listGiven) listHeight = r.Height;               // dragged to another height
            miniList = false;
            Bounds = Folded(r);
        }
    }

    Rectangle Folded(Rectangle r)
    {
        return new Rectangle(r.X, miniUp ? r.Bottom - miniLow : r.Y, r.Width, miniLow);
    }

    // the title bar can be taken hold of on a monitor that is there
    static bool OnScreen(Rectangle r)
    {
        Rectangle grip = new Rectangle(r.X, r.Y, r.Width, 40);
        foreach (Screen screen in Screen.AllScreens)
            if (screen.WorkingArea.IntersectsWith(grip)) return true;
        return false;
    }

    void Caption(Color c)
    {
        int dark = c.GetBrightness() < 0.5f ? 1 : 0;        // light letters on a dark bar, and the other way round
        int caption = c.R | (c.G << 8) | (c.B << 16);       // 0x00BBGGRR
        DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref dark, 4);
        DwmSetWindowAttribute(Handle, DWMWA_CAPTION_COLOR, ref caption, 4);
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == WM_SYSCOMMAND)
        {
            int command = (int)((long)m.WParam & 0xFFF0);
            if (command == CMD_ON_TOP)
            {
                TopMost = !TopMost;
                CheckMenuItem(GetSystemMenu(Handle, false), CMD_ON_TOP, TopMost ? MF_CHECKED : 0);
                Save();
                return;
            }
            if (command == CMD_RELOAD)
            {
                Reload();
                return;
            }
        }
        base.WndProc(ref m);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        Save();
        // the X and Alt+F4 say UserClosing; a plain WM_CLOSE from elsewhere says None
        bool hide = e.CloseReason == CloseReason.UserClosing || e.CloseReason == CloseReason.None;
        if (hide && !quitting)
        {
            e.Cancel = true;                                // the tray brings it back
            Hide();
        }
        base.OnFormClosing(e);
    }

    void Reveal()
    {
        Show();
        if (WindowState == FormWindowState.Minimized) WindowState = lastState;
        Activate();
        SetForegroundWindow(Handle);
    }

    void Reload()
    {
        if (view.CoreWebView2 != null) view.CoreWebView2.Navigate(url);
    }

    // Other launches of this program speak through named events.
    void Listen()
    {
        EventWaitHandle show = Program.Signal("show"), reload = Program.Signal("reload"),
                        quit = Program.Signal("quit");
        WaitHandle[] all = { show, reload, quit };
        Thread t = new Thread(delegate ()
        {
            for (;;)
            {
                int which = WaitHandle.WaitAny(all);
                BeginInvoke((MethodInvoker)delegate
                {
                    if (which == 2) { quitting = true; Close(); return; }
                    if (which == 1) Reload();
                    Reveal();
                });
                if (which == 2) return;
            }
        });
        t.IsBackground = true;
        t.Start();
    }

    // ---- the page -----------------------------------------------------

    async void StartView()
    {
        try
        {
            string extra = "--disable-features=ElasticOverscroll";
            string port;
            if (Program.Options.TryGetValue("debug-port", out port))
                extra += " --remote-debugging-port=" + port;
            view.CreationProperties = new CoreWebView2CreationProperties
            {
                UserDataFolder = Program.Options["data"],
                AdditionalBrowserArguments = extra,
            };
            await view.EnsureCoreWebView2Async(null);
        }
        catch (Exception e)
        {
            if (quitting) return;                           // told to go while starting: not a failure
            Log("no WebView2: " + e.Message);
            Environment.Exit(2);                            // Hellrider falls back to the browser
        }
        CoreWebView2 core = view.CoreWebView2;
        if (quitting || core == null) return;
        core.Settings.AreDefaultContextMenusEnabled = false;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.IsZoomControlEnabled = false;
        core.Settings.AreDevToolsEnabled = Program.Options.ContainsKey("debug-port");
        core.NewWindowRequested += delegate (object s, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
            External(e.Uri);
        };
        core.NavigationStarting += delegate (object s, CoreWebView2NavigationStartingEventArgs e)
        {
            if (!Ours(e.Uri)) { e.Cancel = true; External(e.Uri); }
        };
        core.NavigationCompleted += delegate (object s, CoreWebView2NavigationCompletedEventArgs e)
        {
            if (e.IsSuccess || e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled) return;
            Log("page did not load (" + e.WebErrorStatus + ") - trying again");
            retryTimer.Stop();
            retryTimer.Start();
        };
        core.ProcessFailed += delegate (object s, CoreWebView2ProcessFailedEventArgs e)
        {
            Log("WebView2 process failed: " + e.ProcessFailedKind);
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) Respawn();
            else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited
                     || e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessUnresponsive)
                Reload();
        };
        // the theme chosen in Settings: "caption #rrggbb" colours the title bar
        core.WebMessageReceived += delegate (object s, CoreWebView2WebMessageReceivedEventArgs e)
        {
            try
            {
                string said = e.TryGetWebMessageAsString();
                int rgb;
                if (said == "mini 0") Mini(false);
                else if (said == "mini 1" || said == "mini 2") { Mini(true); MiniList(said == "mini 2"); }
                if (said != null && said.Length == 15 && said.StartsWith("caption #", StringComparison.Ordinal)
                    && int.TryParse(said.Substring(9), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out rgb))
                    Caption(Color.FromArgb(rgb >> 16, (rgb >> 8) & 255, rgb & 255));
            }
            catch (ArgumentException) { }                   // not text: not for us
        };
        await core.AddScriptToExecuteOnDocumentCreatedAsync("window.hellriderShell = true;");
        core.Navigate(url);
    }

    bool Ours(string target)
    {
        Uri a, b;
        if (!Uri.TryCreate(target, UriKind.Absolute, out a) || !Uri.TryCreate(url, UriKind.Absolute, out b))
            return false;
        return a.Scheme == "about" || (a.Host == b.Host && a.Port == b.Port);
    }

    static void External(string target)
    {
        Uri u;
        if (!Uri.TryCreate(target, UriKind.Absolute, out u)) return;
        if (u.Scheme != "http" && u.Scheme != "https") return;
        try { Process.Start(u.AbsoluteUri); }
        catch (Exception e) { Log("could not open " + target + ": " + e.Message); }
    }

    // The engine under the page died. A fresh process beats a blank window.
    void Respawn()
    {
        StringBuilder line = new StringBuilder();
        foreach (string a in Program.Args) line.Append('"').Append(a).Append("\" ");
        Program.Lock.ReleaseMutex();
        Process.Start(Application.ExecutablePath, line.ToString());
        quitting = true;
        Close();
    }

    // ---- where the window was -----------------------------------------

    static int Number(Dictionary<string, string> d, string key, int fallback)
    {
        string text;
        int value;
        if (d.TryGetValue(key, out text)
            && int.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out value))
            return value;
        return fallback;
    }

    void Restore()
    {
        Dictionary<string, string> s = new Dictionary<string, string>();
        try
        {
            foreach (string line in File.ReadAllLines(statePath))
            {
                int at = line.IndexOf('=');
                if (at > 0) s[line.Substring(0, at)] = line.Substring(at + 1).Trim();
            }
        }
        catch (IOException) { }

        Rectangle work = Screen.PrimaryScreen.WorkingArea;
        int w = Number(s, "w", 1500), h = Number(s, "h", 900);
        int x = Number(s, "x", int.MinValue), y = Number(s, "y", int.MinValue);
        Rectangle wanted = new Rectangle(x == int.MinValue ? work.X : x, y == int.MinValue ? work.Y : y, w, h);
        // a monitor unplugged since: the title bar has to land on one that is there
        Rectangle grip = new Rectangle(wanted.X, wanted.Y, wanted.Width, 40);
        bool visible = x != int.MinValue;
        if (visible)
        {
            visible = false;
            foreach (Screen screen in Screen.AllScreens)
                if (screen.WorkingArea.IntersectsWith(grip)) { work = screen.WorkingArea; visible = true; }
        }
        w = Math.Min(Math.Max(w, MinimumSize.Width), work.Width);
        h = Math.Min(Math.Max(h, MinimumSize.Height), work.Height);
        if (!visible)
        {
            x = work.X + (work.Width - w) / 2;
            y = work.Y + (work.Height - h) / 2;
        }
        else
        {
            x = Math.Max(work.X, Math.Min(wanted.X, work.Right - w));
            y = Math.Max(work.Y, Math.Min(wanted.Y, work.Bottom - h));
        }
        Bounds = new Rectangle(x, y, w, h);
        TopMost = Number(s, "on_top", 0) != 0;
        if (Number(s, "maximized", 0) != 0) WindowState = FormWindowState.Maximized;
        lastState = WindowState;
        miniTop = Number(s, "mini_on_top", 1) != 0;
        listHeight = Number(s, "mini_list_h", 0);
        miniBounds = new Rectangle(Number(s, "mini_x", 0), Number(s, "mini_y", 0), Number(s, "mini_w", 0), Number(s, "mini_h", 0));
    }

    void Save()
    {
        Rectangle r = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
        if (r.Width <= 0 || r.Height <= 0) return;
        Rectangle small = !mini ? miniBounds : miniList ? Folded(r) : r;
        int list = miniList && r.Height != listGiven ? r.Height : listHeight;
        bool top = mini ? fullTop : TopMost, maximized = mini ? fullMaximized : lastState == FormWindowState.Maximized;
        if (mini) r = fullBounds;
        string text = string.Format(CultureInfo.InvariantCulture,
            "x={0}\r\ny={1}\r\nw={2}\r\nh={3}\r\nmaximized={4}\r\non_top={5}\r\n",
            r.X, r.Y, r.Width, r.Height, maximized ? 1 : 0, top ? 1 : 0);
        if (small.Width > 0)
            text += string.Format(CultureInfo.InvariantCulture,
                "mini_x={0}\r\nmini_y={1}\r\nmini_w={2}\r\nmini_h={3}\r\nmini_on_top={4}\r\nmini_list_h={5}\r\n",
                small.X, small.Y, small.Width, small.Height, (mini ? TopMost : miniTop) ? 1 : 0, list);
        try
        {
            string fresh = statePath + ".new";
            File.WriteAllText(fresh, text);
            File.Copy(fresh, statePath, true);
            File.Delete(fresh);
        }
        catch (IOException e) { Log("could not save the window position: " + e.Message); }
    }
}

// The user's YouTube Music library, read by YouTube Music's own page.
//
//   HellriderWindow.exe --library signin --data D --out F --script S [--log L]
//   HellriderWindow.exe --library read   --data D --out F --script S [--log L]
//
// "signin" shows a window to sign in to Google in; "read" never shows one. The
// sign-in stays in the browser profile at D, which nothing else uses; F gets
// what library.js reports and holds no key. Exit codes: 0 F is written,
// 3 the window was closed, 5 closed after Google refused the sign-in, 4 it took
// too long, 2 no WebView2.
class LibraryForm : Form
{
    const string Home = "https://music.youtube.com/";
    readonly bool visible = Program.Options["library"] == "signin";
    readonly WebView2 view = new WebView2();
    readonly System.Windows.Forms.Timer giveUp = new System.Windows.Forms.Timer();
    bool sent;

    // One browser profile can be open in several programs at once only when all
    // of them start it with the same arguments (the player window does too).
    public static CoreWebView2CreationProperties Profile()
    {
        return new CoreWebView2CreationProperties
        {
            UserDataFolder = Program.Options["data"],
            AdditionalBrowserArguments = "--autoplay-policy=no-user-gesture-required" +
                " --disable-features=CalculateNativeWinOcclusion --disable-background-timer-throttling" +
                " --disable-renderer-backgrounding --disable-backgrounding-occluded-windows" +
                (Program.Options.ContainsKey("debug-port") ? " --remote-debugging-port=" + Program.Options["debug-port"] : "")
        };
    }

    public LibraryForm()
    {
        Text = "Sign in to YouTube Music - " + Program.Name;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ClientSize = new Size(1000, 760);
        StartPosition = FormStartPosition.CenterScreen;
        if (!visible)
        {
            ShowInTaskbar = false;
            FormBorderStyle = FormBorderStyle.FixedToolWindow;    // not in Alt+Tab either
            StartPosition = FormStartPosition.Manual;
            Location = new Point(-32000, -32000);
            Opacity = 0;
        }
        view.Dock = DockStyle.Fill;
        Controls.Add(view);
        giveUp.Interval = visible ? 15 * 60 * 1000 : 45 * 1000;
        giveUp.Tick += delegate { giveUp.Stop(); Finish(4); };
        giveUp.Start();
        Environment.ExitCode = 3;
        Load += delegate { Start(); };
        Shown += delegate
        {
            if (!visible) return;
            TopMost = true;                                 // started from the background: come to the front once
            Activate();
            TopMost = false;
        };
    }

    protected override bool ShowWithoutActivation { get { return !visible; } }

    void Finish(int code)
    {
        Environment.ExitCode = code;
        Close();
    }

    static bool Https(string target)
    {
        Uri u;
        return Uri.TryCreate(target, UriKind.Absolute, out u) && (u.Scheme == "https" || u.Scheme == "about");
    }

    async void Start()
    {
        string script;
        try
        {
            script = File.ReadAllText(Program.Options["script"], Encoding.UTF8);
            view.CreationProperties = Profile();
            await view.EnsureCoreWebView2Async(null);
        }
        catch (Exception e)
        {
            Shell.Log("library: " + e.Message);
            Finish(2);
            return;
        }
        CoreWebView2 core = view.CoreWebView2;
        if (core == null) return;
        core.IsMuted = true;
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.IsPasswordAutosaveEnabled = false;
        core.Settings.IsGeneralAutofillEnabled = false;
        core.NewWindowRequested += delegate (object s, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
            if (Https(e.Uri)) core.Navigate(e.Uri);
        };
        core.NavigationStarting += delegate (object s, CoreWebView2NavigationStartingEventArgs e)
        {
            if (!Https(e.Uri)) e.Cancel = true;
        };
        core.NavigationCompleted += delegate (object s, CoreWebView2NavigationCompletedEventArgs e)
        {
            // Google's page saying "this browser or app may not be secure"
            if (core.Source.StartsWith("https://accounts.google.com/", StringComparison.Ordinal))
                Environment.ExitCode = core.Source.Contains("/rejected") || core.Source.Contains("disallowed_useragent") ? 5 : 3;
            if (e.IsSuccess && core.Source.StartsWith(Home, StringComparison.Ordinal))
                core.ExecuteScriptAsync(script);
            else if (!e.IsSuccess && !visible && e.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
                Shell.Log("library: page did not load (" + e.WebErrorStatus + ")");
        };
        core.WebMessageReceived += delegate (object s, CoreWebView2WebMessageReceivedEventArgs e)
        {
            if (!e.Source.StartsWith(Home, StringComparison.Ordinal)) return;
            string said;
            try { said = e.TryGetWebMessageAsString(); }
            catch (ArgumentException) { return; }
            if (said != null) Heard(core, said);
        };
        core.Navigate(Home);
    }

    void Heard(CoreWebView2 core, string said)
    {
        if (visible && said.StartsWith("{\"signedIn\":false", StringComparison.Ordinal))
        {
            // not signed in yet: straight to Google's page, once; after that the page's own button is there
            int at = said.IndexOf("https://accounts.google.com/", StringComparison.Ordinal);
            int end = at < 0 ? -1 : said.IndexOf('"', at);
            if (end > at && !sent)
            {
                sent = true;
                core.Navigate(said.Substring(at, end - at).Replace("\\u0026", "&").Replace("\\/", "/"));
            }
            return;
        }
        try { File.WriteAllText(Program.Options["out"], said, new UTF8Encoding(false)); }
        catch (IOException e) { Shell.Log("library: " + e.Message); Finish(4); return; }
        Finish(0);
    }
}

// The page that plays the music: music.youtube.com, unseen, with the user's own
// sign-in (the browser profile LibraryForm signs in to).
//
//   HellriderWindow.exe --player --data D --script S [--log L] [--debug-port N]
//
// app/player.py talks to it in lines. In: "page <json>" for player.js, "show",
// "hide", "reload", "quit"; the end of the input means Hellrider is gone. Out:
// "page <json>" from player.js, "browser <pid>", "loaded", "failed <why>",
// "crashed <what>", "hidden". Exit codes: 0 asked to, 2 no WebView2, 6 the
// browser part ended.
class PlayerForm : Form
{
    const string Home = "https://music.youtube.com/";
    string start = Home;
    readonly WebView2 view = new WebView2();
    readonly StreamWriter said = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
    readonly System.Windows.Forms.Timer again = new System.Windows.Forms.Timer();
    bool leaving;

    public PlayerForm()
    {
        said.AutoFlush = true;
        Text = "YouTube Music - " + Program.Name;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ShowInTaskbar = false;
        StartPosition = FormStartPosition.Manual;
        Bounds = new Rectangle(-32000, -32000, 1100, 760);
        Opacity = 0;
        view.Dock = DockStyle.Fill;
        Controls.Add(view);
        again.Interval = 5000;
        again.Tick += delegate { again.Stop(); if (view.CoreWebView2 != null) view.CoreWebView2.Reload(); };
        Load += delegate { Start(); };
    }

    protected override bool ShowWithoutActivation { get { return true; } }

    protected override CreateParams CreateParams
    {
        get
        {
            CreateParams p = base.CreateParams;
            p.ExStyle |= 0x80;                      // a tool window: not in Alt+Tab
            return p;
        }
    }

    void Say(string line)
    {
        try { said.WriteLine(line.Replace('\n', ' ').Replace('\r', ' ')); }
        catch (IOException) { Leave(0); }
        catch (ObjectDisposedException) { }
    }

    void Leave(int code)
    {
        if (leaving) return;
        leaving = true;
        Environment.ExitCode = code;
        Close();
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (!leaving && e.CloseReason == CloseReason.UserClosing)
        {
            e.Cancel = true;                        // its X only puts it away: the music goes on
            PutAway();
        }
        base.OnFormClosing(e);
    }

    void PutAway()
    {
        Opacity = 0;
        Location = new Point(-32000, -32000);
        Say("hidden");
    }

    void BringOut()
    {
        Rectangle at = Screen.PrimaryScreen.WorkingArea;
        if (WindowState != FormWindowState.Normal) WindowState = FormWindowState.Normal;
        Location = new Point(at.X + Math.Max(0, (at.Width - Width) / 2), at.Y + Math.Max(0, (at.Height - Height) / 2));
        Opacity = 1;
        TopMost = true;
        BringToFront();
        TopMost = false;
    }

    static bool Https(string target)
    {
        Uri u;
        return Uri.TryCreate(target, UriKind.Absolute, out u) && (u.Scheme == "https" || u.Scheme == "about");
    }

    async void Start()
    {
        CoreWebView2 core;
        try
        {
            string script = File.ReadAllText(Program.Options["script"], Encoding.UTF8);
            view.CreationProperties = LibraryForm.Profile();
            await view.EnsureCoreWebView2Async(null);
            core = view.CoreWebView2;
            // To play on one sound device the page has to be allowed to see them all, and the
            // browser ties that to the microphone. player.js takes the microphone itself away again.
            await core.Profile.SetPermissionStateAsync(CoreWebView2PermissionKind.Microphone, "https://music.youtube.com",
                                                       CoreWebView2PermissionState.Allow);
            await core.AddScriptToExecuteOnDocumentCreatedAsync(script);
        }
        catch (Exception e)
        {
            Shell.Log("player: " + e.Message);
            Say("failed " + e.Message);
            Leave(2);
            return;
        }
        core.Settings.AreDevToolsEnabled = Program.Options.ContainsKey("debug-port");
        core.Settings.IsPasswordAutosaveEnabled = false;
        core.Settings.IsGeneralAutofillEnabled = false;
        core.PermissionRequested += delegate (object s, CoreWebView2PermissionRequestedEventArgs e)
        {
            e.State = CoreWebView2PermissionState.Deny;
        };
        core.NewWindowRequested += delegate (object s, CoreWebView2NewWindowRequestedEventArgs e) { e.Handled = true; };
        core.NavigationStarting += delegate (object s, CoreWebView2NavigationStartingEventArgs e)
        {
            if (!Https(e.Uri)) e.Cancel = true;
        };
        core.NavigationCompleted += delegate (object s, CoreWebView2NavigationCompletedEventArgs e)
        {
            if (e.IsSuccess) { Say("loaded"); return; }
            if (e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled) return;
            Shell.Log("player: page did not load (" + e.WebErrorStatus + ")");
            Say("failed " + e.WebErrorStatus);
            again.Start();
        };
        core.WebMessageReceived += delegate (object s, CoreWebView2WebMessageReceivedEventArgs e)
        {
            if (!e.Source.StartsWith(Home, StringComparison.Ordinal)) return;
            string text;
            try { text = e.TryGetWebMessageAsString(); }
            catch (ArgumentException) { return; }
            if (text != null) Say("page " + text);
        };
        core.ProcessFailed += delegate (object s, CoreWebView2ProcessFailedEventArgs e)
        {
            Shell.Log("player: " + e.ProcessFailedKind);
            Say("crashed " + e.ProcessFailedKind);
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) Leave(6);
            else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited
                     || e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessUnresponsive) core.Reload();
        };
        // for the tests: a folder that stands in for the site, under the site's own name
        string stand;
        if (Program.Options.TryGetValue("simulate", out stand))
        {
            core.SetVirtualHostNameToFolderMapping("music.youtube.com", stand, CoreWebView2HostResourceAccessKind.Allow);
            start = Home + "index.html";
        }
        Say("browser " + core.BrowserProcessId);
        var listen = new Thread(Listen);
        listen.IsBackground = true;
        listen.Start();
        core.Navigate(start);
    }

    void Listen()
    {
        try
        {
            var from = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
            string line;
            while ((line = from.ReadLine()) != null)
            {
                string order = line;
                BeginInvoke((MethodInvoker)delegate { Order(order); });
            }
        }
        catch (IOException) { }
        catch (InvalidOperationException) { return; }    // the window has gone already
        try { BeginInvoke((MethodInvoker)delegate { Leave(0); }); }
        catch (InvalidOperationException) { }
    }

    void Order(string line)
    {
        if (leaving || view.CoreWebView2 == null) return;
        if (line.StartsWith("page ", StringComparison.Ordinal))
        {
            if (view.CoreWebView2.Source.StartsWith(Home, StringComparison.Ordinal))
                view.CoreWebView2.PostWebMessageAsString(line.Substring(5));
        }
        else if (line == "show") BringOut();
        else if (line == "hide") PutAway();
        else if (line == "reload") view.CoreWebView2.Navigate(start);
        else if (line == "quit") Leave(0);
    }
}
