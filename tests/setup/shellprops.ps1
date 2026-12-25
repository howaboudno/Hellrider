# What Windows' shell knows about a shortcut or a window (try_setup.py).
#   -Link F [-SetId X]     the AppUserModelID of a shortcut, set first if asked
#   -WindowOf PID          the relaunch command, name, icon and ID of its window
param([string]$Link, [string]$SetId, [int]$WindowOf)
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices; using System.Text;
public static class ShellProps {
    [StructLayout(LayoutKind.Sequential, Pack = 4)] public struct Key { public Guid f; public uint id; }
    [StructLayout(LayoutKind.Sequential)] public struct Var { public ushort vt, a, b, c; public IntPtr p, q; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IStore { void GetCount(out uint n); void GetAt(uint i, out Key k); void GetValue(ref Key k, out Var v);
                              void SetValue(ref Key k, ref Var v); void Commit(); }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid iid, out IStore s);
    [DllImport("shell32.dll", PreserveSig = false)]
    static extern void SHGetPropertyStoreForWindow(IntPtr w, ref Guid iid, out IStore s);
    delegate bool Each(IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each e, IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w, out int pid);
    static Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
    static string Get(IStore s, uint id) {
        Key k = new Key { f = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), id = id }; Var v; s.GetValue(ref k, out v);
        return v.vt == 31 ? Marshal.PtrToStringUni(v.p) : "";
    }
    public static string Link(string path, string id) {
        IStore s;
        if (!string.IsNullOrEmpty(id)) {
            SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out s);
            Key k = new Key { f = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), id = 5 };
            Var v = new Var { vt = 31, p = Marshal.StringToCoTaskMemUni(id) };
            s.SetValue(ref k, ref v); s.Commit(); Marshal.FinalReleaseComObject(s);
        }
        SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 0, ref iid, out s);
        return Get(s, 5);
    }
    public static string Window(int pid) {
        string found = "";
        EnumWindows(delegate(IntPtr w, IntPtr l) {
            int p; GetWindowThreadProcessId(w, out p);
            if (p == pid) { IStore s; SHGetPropertyStoreForWindow(w, ref iid, out s);
                if (Get(s, 2) != "") found = Get(s, 2) + "|" + Get(s, 4) + "|" + Get(s, 3) + "|" + Get(s, 5); }
            return true; }, IntPtr.Zero);
        return found;
    }
}
'@
if ($Link) { [ShellProps]::Link($Link, $SetId) } else { [ShellProps]::Window($WindowOf) }
