// The Windows side of desktop control: moves the real mouse and presses
// real keys. desktop.py starts it once (through powershell.exe, which
// compiles it with Add-Type) and then writes one command per line:
//
//   m 0.5 0.25        move the cursor (0..1 of the primary screen)
//   d L | d R         mouse button down (left / right)
//   u L | u R         mouse button up
//   w -120            wheel (120 = one notch, positive = up)
//   k 17 16 84e       key combo: virtual-key codes pressed in order and
//                     released in reverse ("e" = extended key, e.g. arrows)
//   t <base64 utf8>   type text (any language, accents included)
//
// It answers "ready <width> <height>" once, on stdout.
// C# 5 on purpose: Windows PowerShell 5.1 compiles with the old compiler.

using System;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;

public static class DesktopHands
{
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int index);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags, int dx, int dy, int data, UIntPtr extra);
    [DllImport("user32.dll")] static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
    [DllImport("user32.dll")] static extern uint SendInput(uint count, INPUT[] inputs, int size);

    [StructLayout(LayoutKind.Sequential)]
    struct KEYBDINPUT { public ushort wVk; public ushort wScan; public uint dwFlags; public uint time; public IntPtr dwExtraInfo; }

    // 40 bytes = sizeof(INPUT) on 64-bit Windows (the union is sized by MOUSEINPUT)
    [StructLayout(LayoutKind.Explicit, Size = 40)]
    struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KEYBDINPUT ki; }

    const uint LEFTDOWN = 0x02, LEFTUP = 0x04, RIGHTDOWN = 0x08, RIGHTUP = 0x10, WHEEL = 0x800;
    const uint KEY_EXTENDED = 0x1, KEY_UP = 0x2, KEY_UNICODE = 0x4;

    public static void Run()
    {
        // real pixels, not the scaled ones (125% / 150% displays)
        SetProcessDPIAware();
        Console.Out.WriteLine("ready " + GetSystemMetrics(0) + " " + GetSystemMetrics(1));
        Console.Out.Flush();
        string line;
        while ((line = Console.In.ReadLine()) != null)
        {
            try { Handle(line.Split(' ')); }
            catch (Exception e) { Console.Error.WriteLine(e.Message); }
        }
    }

    static void Handle(string[] p)
    {
        switch (p[0])
        {
            case "m":
                double x = double.Parse(p[1], CultureInfo.InvariantCulture);
                double y = double.Parse(p[2], CultureInfo.InvariantCulture);
                int w = GetSystemMetrics(0), h = GetSystemMetrics(1);
                SetCursorPos((int)Math.Round(x * (w - 1)), (int)Math.Round(y * (h - 1)));
                break;
            case "d":
                mouse_event(p[1] == "R" ? RIGHTDOWN : LEFTDOWN, 0, 0, 0, UIntPtr.Zero);
                break;
            case "u":
                mouse_event(p[1] == "R" ? RIGHTUP : LEFTUP, 0, 0, 0, UIntPtr.Zero);
                break;
            case "w":
                mouse_event(WHEEL, 0, 0, int.Parse(p[1], CultureInfo.InvariantCulture), UIntPtr.Zero);
                break;
            case "k":
                Combo(p);
                break;
            case "t":
                Type(Encoding.UTF8.GetString(Convert.FromBase64String(p[1])));
                break;
        }
    }

    static void Combo(string[] p)
    {
        int n = p.Length - 1;
        byte[] vks = new byte[n];
        uint[] ext = new uint[n];
        for (int i = 0; i < n; i++)
        {
            string tok = p[i + 1];
            ext[i] = tok.EndsWith("e") ? KEY_EXTENDED : 0;
            vks[i] = byte.Parse(tok.TrimEnd('e'), CultureInfo.InvariantCulture);
        }
        for (int i = 0; i < n; i++) keybd_event(vks[i], 0, ext[i], UIntPtr.Zero);
        for (int i = n - 1; i >= 0; i--) keybd_event(vks[i], 0, ext[i] | KEY_UP, UIntPtr.Zero);
    }

    static void Type(string text)
    {
        foreach (char c in text)
        {
            if (c == '\r') continue;
            if (c == '\n')
            {
                keybd_event(0x0D, 0, 0, UIntPtr.Zero);
                keybd_event(0x0D, 0, KEY_UP, UIntPtr.Zero);
                continue;
            }
            INPUT[] keys = new INPUT[2];
            keys[0].type = 1; keys[0].ki.wScan = c; keys[0].ki.dwFlags = KEY_UNICODE;
            keys[1].type = 1; keys[1].ki.wScan = c; keys[1].ki.dwFlags = KEY_UNICODE | KEY_UP;
            SendInput(2, keys, Marshal.SizeOf(typeof(INPUT)));
        }
    }
}
