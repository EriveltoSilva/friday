// Windows itself: the calls into user32, the open windows, the mouse and keyboard (part of helper.cs: the BAIO's hands on Windows)

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;

static partial class Hands
{
    // ---------- Win32 ----------

    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
    [StructLayout(LayoutKind.Sequential)] struct MOUSEINPUT { public int dx, dy; public uint data, flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Sequential)] struct KEYBDINPUT { public ushort vk, scan; public uint flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Explicit)] struct INPUTU { [FieldOffset(0)] public MOUSEINPUT mi; [FieldOffset(0)] public KEYBDINPUT ki; }
    [StructLayout(LayoutKind.Sequential)] struct INPUT { public uint type; public INPUTU u; }
    delegate bool EnumProc(IntPtr h, IntPtr l);

    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(POINT p);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUTINFO i);
    [DllImport("user32.dll")] static extern uint SendInput(uint n, INPUT[] i, int size);
    [DllImport("user32.dll")] static extern short VkKeyScan(char c);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern void keybd_event(byte vk, byte scan, uint flags, IntPtr extra);

    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);

    /// The window as a PNG (base64), drawn by the window itself (works behind others).
    static string Capture(Win w)
    {
        RECT r; GetWindowRect(w.H, out r);
        int width = Math.Max(1, r.R - r.L), height = Math.Max(1, r.B - r.T);
        using (var bmp = new System.Drawing.Bitmap(width, height))
        {
            using (var g = System.Drawing.Graphics.FromImage(bmp))
            {
                IntPtr dc = g.GetHdc();
                bool ok = PrintWindow(w.H, dc, 2 /* PW_RENDERFULLCONTENT */);
                g.ReleaseHdc(dc);
                if (!ok) g.CopyFromScreen(r.L, r.T, 0, 0, bmp.Size);
            }
            using (var ms = new System.IO.MemoryStream())
            {
                bmp.Save(ms, System.Drawing.Imaging.ImageFormat.Png);
                return Convert.ToBase64String(ms.ToArray());
            }
        }
    }

    static string Title(IntPtr h) { var s = new StringBuilder(512); GetWindowText(h, s, 512); return s.ToString(); }

    static string Exe(uint pid)
    {
        try { return Process.GetProcessById((int)pid).ProcessName.ToLowerInvariant(); } catch { return ""; }
    }

    static uint Pid(IntPtr h) { uint pid; GetWindowThreadProcessId(h, out pid); return pid; }

    static uint IdleMs()
    {
        var li = new LASTINPUTINFO(); li.cbSize = (uint)Marshal.SizeOf(li);
        return GetLastInputInfo(ref li) ? (uint)Environment.TickCount - li.dwTime : uint.MaxValue;
    }

    static uint LastInputTick()
    {
        var li = new LASTINPUTINFO(); li.cbSize = (uint)Marshal.SizeOf(li);
        GetLastInputInfo(ref li);
        return li.dwTime;
    }

    // ---------- windows ----------

    class Win { public IntPtr H; public string Title; public string App; public uint Pid; }

    static List<Win> Windows()
    {
        var all = new List<Win>();
        uint me = (uint)Process.GetCurrentProcess().Id;
        EnumWindows(delegate (IntPtr h, IntPtr l) {
            if (!IsWindowVisible(h)) return true;
            string t = Title(h);
            if (t.Length == 0) return true;
            uint pid = Pid(h);
            if (pid == me) return true;
            string exe = Exe(pid);
            if (exe == "applicationframehost" && t == "") return true;
            if (t == "Program Manager") return true;
            all.Add(new Win { H = h, Title = t, App = exe, Pid = pid });
            return true;
        }, IntPtr.Zero);
        return all; // front to back (z-order)
    }

    static Win Resolve(string want)
    {
        string w = Fold(want);
        if (w.Length == 0) return null;
        var wins = Windows();
        foreach (var x in wins) if (Fold(x.Title) == w || x.App == w || x.App == w.Replace(".exe", "")) return x;
        foreach (var x in wins) if (Fold(x.Title).Contains(w)) return x;
        return null;
    }

    static Dictionary<string, object> Info(Win w)
    {
        return new Dictionary<string, object> { { "id", w.H.ToInt64() }, { "title", Title(w.H) }, { "app", w.App }, { "pid", w.Pid } };
    }

    static string HandsOffAt(int x, int y)
    {
        var p = new POINT { X = x, Y = y };
        IntPtr h = GetAncestor(WindowFromPoint(p), 2 /* GA_ROOT */);
        return h == IntPtr.Zero ? null : HandsOff(Exe(Pid(h)), Title(h));
    }

    static string FrontHandsOff()
    {
        IntPtr h = GetForegroundWindow();
        return h == IntPtr.Zero ? null : HandsOff(Exe(Pid(h)), Title(h));
    }

    // ---------- input ----------

    static uint ourInputAt; // the last tick our own input happened (the user's comes after it)
    static POINT? savedCursor;

    static void Send(INPUT[] inputs)
    {
        SendInput((uint)inputs.Length, inputs, Marshal.SizeOf(typeof(INPUT)));
        Thread.Sleep(30);
        ourInputAt = LastInputTick();
    }

    static INPUT Key(ushort vk, ushort scan, uint flags)
    {
        var i = new INPUT { type = 1 }; i.u.ki = new KEYBDINPUT { vk = vk, scan = scan, flags = flags }; return i;
    }

    static INPUT Mouse(uint flags)
    {
        var i = new INPUT { type = 0 }; i.u.mi = new MOUSEINPUT { flags = flags }; return i;
    }

    static void TypeText(string s)
    {
        var inputs = new List<INPUT>();
        foreach (char ch in s.Replace("\r\n", "\n"))
        {
            if (ch == '\n') { inputs.Add(Key(0x0D, 0, 0)); inputs.Add(Key(0x0D, 0, 2)); continue; }
            inputs.Add(Key(0, ch, 4 /* UNICODE */)); inputs.Add(Key(0, ch, 4 | 2));
        }
        for (int i = 0; i < inputs.Count; i += 40) Send(inputs.Skip(i).Take(40).ToArray());
    }

    static readonly Dictionary<string, ushort> VK = new Dictionary<string, ushort> {
        {"ctrl", 0x11}, {"control", 0x11}, {"alt", 0x12}, {"shift", 0x10}, {"win", 0x5B}, {"enter", 0x0D},
        {"tab", 0x09}, {"esc", 0x1B}, {"escape", 0x1B}, {"space", 0x20}, {"backspace", 0x08}, {"delete", 0x2E},
        {"del", 0x2E}, {"home", 0x24}, {"end", 0x23}, {"pageup", 0x21}, {"pagedown", 0x22}, {"up", 0x26},
        {"down", 0x28}, {"left", 0x25}, {"right", 0x27}, {"insert", 0x2D},
    };

    static bool PressKeys(string combo)
    {
        var vks = new List<ushort>();
        foreach (string part in combo.ToLowerInvariant().Split('+'))
        {
            string k = part.Trim();
            ushort vk;
            if (VK.TryGetValue(k, out vk)) vks.Add(vk);
            else if (Regex.IsMatch(k, "^f([1-9]|1[0-2])$")) vks.Add((ushort)(0x6F + int.Parse(k.Substring(1))));
            else if (k.Length == 1) vks.Add((ushort)(VkKeyScan(k[0]) & 0xFF));
            else return false;
        }
        if (vks.Count == 0 || vks.Count > 4) return false;
        var inputs = new List<INPUT>();
        foreach (var v in vks) inputs.Add(Key(v, 0, 0));
        for (int i = vks.Count - 1; i >= 0; i--) inputs.Add(Key(vks[i], 0, 2));
        Send(inputs.ToArray());
        return true;
    }

    /// The real cursor: only after the user left the mouse and keyboard for 1 s (8 s at most).
    static bool BorrowCursor()
    {
        if (savedCursor.HasValue) return true;
        Progress(new Dictionary<string, object> { { "ev", "borrow" } });
        var until = DateTime.UtcNow.AddSeconds(8);
        while (IdleMs() < 1000)
        {
            if (DateTime.UtcNow > until) return false;
            Thread.Sleep(100);
        }
        POINT p; GetCursorPos(out p);
        savedCursor = p;
        ourInputAt = LastInputTick();
        return true;
    }

    static void GiveBack()
    {
        if (!savedCursor.HasValue) return;
        SetCursorPos(savedCursor.Value.X, savedCursor.Value.Y);
        savedCursor = null;
        Progress(new Dictionary<string, object> { { "ev", "return" } });
    }

    static void ClickAt(int x, int y)
    {
        SetCursorPos(x, y);
        Thread.Sleep(40);
        Send(new[] { Mouse(2 /* LEFTDOWN */), Mouse(4 /* LEFTUP */) });
    }

    static void Bring(Win w)
    {
        if (IsIconic(w.H)) ShowWindow(w.H, 9 /* SW_RESTORE */);
        if (GetForegroundWindow() == w.H) return;
        keybd_event(0x12, 0, 0, IntPtr.Zero); keybd_event(0x12, 0, 2, IntPtr.Zero); // lets SetForegroundWindow work
        SetForegroundWindow(w.H);
        Thread.Sleep(150);
        ourInputAt = LastInputTick();
    }
}
