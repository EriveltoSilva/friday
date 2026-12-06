// The BAIO's hands on Windows: see the open windows, read one window's controls (UI
// Automation) and work them with a short plan. One command per run:
//
//   baio-hands windows                 -> {"ok":true,"windows":[{id,title,app,pid}]}
//   baio-hands ui   <json>             {window, extra}   -> controls, numbered
//   baio-hands act  <json>             {window, steps, confirmed, extra}
//   baio-hands capture <json>          {window, extra}   -> {png: base64}
//   baio-hands --self-test             the pure checks (CI)
//
// The result is one JSON line on stdout; progress (for the overlay) are lines that start
// with "@" on stderr. A line "stop" on stdin stops between steps (Electron also kills the
// process: whatever comes first).
//
// Safety, checked here again even though the server checked the plan
// (backend/src/devices/safety.py has the same lists):
//   - never in the apps of HANDS_OFF (or the policy's extra ones): not the window acted
//     on, not the one in front before a step, not the one under a click;
//   - risky clicks (delete, pay, send, sign...) only with "confirmed" (the user's yes);
//   - never types a password, never types outside a text field;
//   - stops when the user touches the mouse or keyboard (GetLastInputInfo), and borrows
//     the cursor only after 1 s without the user's input, giving it back at the end.
//
// C# 5 (the compiler that ships with Windows: .NET Framework 4's csc.exe); helper.mjs builds it
// from helper.cs, helper-win32.cs and helper-act.cs.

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
    // ---------- the lists (same as backend/src/devices/safety.py) ----------

    static readonly Dictionary<string, string> HANDS_OFF = new Dictionary<string, string> {
        {"cmd", "Linha de comandos"}, {"powershell", "PowerShell"}, {"powershell_ise", "PowerShell"},
        {"pwsh", "PowerShell"}, {"windowsterminal", "Terminal"}, {"openconsole", "Terminal"},
        {"conhost", "Consola"}, {"wsl", "WSL"}, {"wslhost", "WSL"}, {"mintty", "mintty"}, {"putty", "PuTTY"},
        {"regedit", "Editor de Registo"}, {"mmc", "Consola de gestão"}, {"taskmgr", "Gestor de Tarefas"},
        {"consent", "Controlo de Conta de Utilizador"}, {"credentialuibroker", "Segurança do Windows"},
        {"1password", "1Password"}, {"bitwarden", "Bitwarden"}, {"keepass", "KeePass"},
        {"keepassxc", "KeePassXC"}, {"lastpass", "LastPass"}, {"mstsc", "Ambiente de Trabalho Remoto"},
        {"msra", "Assistência Remota"}, {"gpedit", "Política de Grupo"}, {"secpol", "Política de Segurança"},
        {"services", "Serviços"}, {"compmgmt", "Gestão de Computadores"}, {"certmgr", "Certificados"},
    };
    static readonly Regex TITLE_WORDS = new Regex(
        @"\b(power\s?shell|linha de comandos|command prompt|terminal|regedit|editor de registo|" +
        @"registry editor|gestor de tarefas|task manager|credential manager|gestor de credenciais|" +
        @"gestão de credenciais|ambiente de trabalho remoto|remote desktop|keepass|bitwarden|" +
        @"1password|lastpass)\b", RegexOptions.IgnoreCase);
    static readonly Regex RISKY = new Regex(
        @"\b(apag\w*|elimin\w*|exclu\w*|remov\w*|pag(ar|amento|ue)\w*|transfer\w*|envi(ar|e|o)\w*|" +
        @"submet\w*|aprov\w*|autoriz\w*|assin\w*|levant\w*|debit\w*|compr(ar|a)\b|encomend\w*|" +
        @"confirmar (o |a )?(pagamento|transfer\w*|opera\w*|encomenda)|cancelar (a |o )?(conta|" +
        @"subscri\w*|cart[aã]o|encomenda)|terminar sess[aã]o|sair da conta|format\w*|desinstal\w*|" +
        @"publica\w*|delete|remove|erase|wipe|pay\w*|purchase|buy|checkout|send|submit|approve|" +
        @"authori[sz]e|sign( out|-out)?|withdraw|uninstall|publish|log ?out|place order)\b",
        RegexOptions.IgnoreCase);
    const int MAX_STEPS = 40;
    const int MAX_CONTROLS = 300;

    static List<string> extra = new List<string>();

    public static string HandsOff(string exe, string title)
    {
        string e = (exe ?? "").ToLowerInvariant();
        if (e.EndsWith(".exe")) e = e.Substring(0, e.Length - 4);
        string t = (title ?? "").ToLowerInvariant();
        string name;
        if (HANDS_OFF.TryGetValue(e, out name)) return name;
        foreach (string x in extra)
        {
            string w = (x ?? "").Trim().ToLowerInvariant();
            if (w.Length == 0) continue;
            if (e == w || e == w.Replace(".exe", "") || t.Contains(w)) return x;
        }
        Match m = TITLE_WORDS.Match(title ?? "");
        return m.Success ? m.Groups[1].Value : null;
    }

    public static bool Risky(string text) { return RISKY.IsMatch(text ?? ""); }

    public static string Fold(string s)
    {
        string d = (s ?? "").Normalize(NormalizationForm.FormD);
        var b = new StringBuilder();
        foreach (char c in d)
            if (System.Globalization.CharUnicodeInfo.GetUnicodeCategory(c) != System.Globalization.UnicodeCategory.NonSpacingMark)
                b.Append(c);
        return Regex.Replace(b.ToString().ToLowerInvariant().Replace("…", "...").Replace("&", ""), @"\s+", " ").Trim();
    }

    /// Did typed text land? From the field's value before and after (null: unreadable).
    public static string TypeVerdict(string before, string now, string text)
    {
        if (string.IsNullOrEmpty(now)) return "Unconfirmed";
        string want = Fold(text);
        if (want.Length > 40) want = want.Substring(0, 40);
        return (now == (before ?? "") && !Fold(now).Contains(want)) ? "Dropped" : "Took";
    }

    // ---------- output ----------

    static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 16 * 1024 * 1024 };

    static void Out(Dictionary<string, object> v)
    {
        GiveBack();
        Console.Out.WriteLine(Json.Serialize(v));
        Console.Out.Flush();
        Environment.Exit(0);
    }

    static void Fail(string msg, List<string> done)
    {
        var v = new Dictionary<string, object> { { "ok", false }, { "error", msg } };
        if (done != null) v["done"] = done;
        Out(v);
    }

    static void Progress(Dictionary<string, object> v)
    {
        Console.Error.WriteLine("@" + Json.Serialize(v));
        Console.Error.Flush();
    }

    static object Box(System.Windows.Rect r)
    {
        if (r.IsEmpty || double.IsInfinity(r.X)) return null;
        return new[] { (int)r.X, (int)r.Y, (int)r.Width, (int)r.Height };
    }

    // ---------- main ----------

    static int SelfTest()
    {
        var checks = new Dictionary<string, bool> {
            { "cmd is hands off", HandsOff("cmd.exe", "x") == "Linha de comandos" },
            { "a title is hands off", HandsOff("x", "Windows PowerShell") == "PowerShell" },
            { "notepad is fine", HandsOff("notepad", "Sem título - Bloco de notas") == null },
            { "pay is risky", Risky("Confirmar pagamento") && Risky("Send") },
            { "save is not", !Risky("Guardar") },
            { "fold", Fold("  Olá   Ação… ") == "ola acao..." },
            { "took", TypeVerdict("", "olá", "olá") == "Took" },
            { "dropped", TypeVerdict("abc", "abc", "olá") == "Dropped" },
            { "unconfirmed", TypeVerdict("", null, "olá") == "Unconfirmed" },
        };
        int bad = 0;
        foreach (var kv in checks) { Console.WriteLine((kv.Value ? "ok " : "FAIL ") + kv.Key); if (!kv.Value) bad++; }
        return bad;
    }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        if (args.Length == 0) { Fail("falta o comando", null); return 1; }
        if (args[0] == "--self-test") return SelfTest();
        SetProcessDPIAware();
        var watch = new Thread(delegate () {
            try { string line; while ((line = Console.In.ReadLine()) != null) if (line.Trim() == "stop") stopAsked = true; } catch { }
        });
        watch.IsBackground = true;
        watch.Start();
        var input = args.Length > 1 ? Json.Deserialize<Dictionary<string, object>>(args[1]) : new Dictionary<string, object>();
        if (input.ContainsKey("ocr")) ocrScript = Str(input, "ocr");
        object ex;
        if (input.TryGetValue("extra", out ex) && ex is System.Collections.ArrayList)
            foreach (object x in (System.Collections.ArrayList)ex) extra.Add(Convert.ToString(x));
        try
        {
            switch (args[0])
            {
                case "windows":
                {
                    var list = new List<object>();
                    foreach (var w in Windows()) list.Add(Info(w));
                    Out(new Dictionary<string, object> { { "ok", true }, { "windows", list } });
                    break;
                }
                case "ui":
                {
                    Win w = Resolve(Str(input, "window"));
                    if (w == null) Fail("não encontrei a janela «" + Str(input, "window") + "»", null);
                    string off = HandsOff(w.App, w.Title);
                    if (off != null) Fail("não leio " + off + ": é uma das aplicações em que nunca toco", null);
                    Out(Ui(w));
                    break;
                }
                case "capture":
                {
                    Win w = Resolve(Str(input, "window"));
                    if (w == null) Fail("não encontrei a janela «" + Str(input, "window") + "»", null);
                    string off = HandsOff(w.App, w.Title);
                    if (off != null) Fail("não capturo " + off + ": é uma das aplicações em que nunca toco", null);
                    var cap = Info(w);
                    Out(new Dictionary<string, object> { { "ok", true }, { "window", cap }, { "png", Capture(w) } });
                    break;
                }
                case "act":
                    Act(input);
                    break;
                default:
                    Fail("não conheço o comando «" + args[0] + "»", null);
                    break;
            }
        }
        catch (Exception e) { Fail(e.Message, null); }
        return 0;
    }
}
