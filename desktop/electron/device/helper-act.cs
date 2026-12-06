// Reading a window's controls (UI Automation) and doing a plan's steps (part of helper.cs: the BAIO's hands on Windows)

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
    // ---------- controls ----------

    static readonly ControlType[] SHOWN = {
        ControlType.Button, ControlType.Edit, ControlType.ComboBox, ControlType.CheckBox, ControlType.RadioButton,
        ControlType.ListItem, ControlType.MenuItem, ControlType.Hyperlink, ControlType.TabItem, ControlType.TreeItem,
        ControlType.Document, ControlType.Slider, ControlType.Spinner, ControlType.DataItem, ControlType.SplitButton,
    };

    static List<AutomationElement> Walk(Win w, List<string> texts)
    {
        var found = new List<AutomationElement>();
        AutomationElement root = AutomationElement.FromHandle(w.H);
        var stack = new Stack<AutomationElement>();
        stack.Push(root);
        int seen = 0;
        while (stack.Count > 0 && found.Count < MAX_CONTROLS && seen < 4000)
        {
            AutomationElement el = stack.Pop();
            seen++;
            try
            {
                var c = el.Current;
                if (el != root && c.IsOffscreen) continue;
                if (SHOWN.Contains(c.ControlType)) found.Add(el);
                else if (texts != null && c.ControlType == ControlType.Text && c.Name.Length > 0 && texts.Count < 200) texts.Add(c.Name);
                var kids = new List<AutomationElement>();
                for (var k = TreeWalker.ControlViewWalker.GetFirstChild(el); k != null; k = TreeWalker.ControlViewWalker.GetNextSibling(k))
                    kids.Add(k);
                for (int i = kids.Count - 1; i >= 0; i--) stack.Push(kids[i]);
            }
            catch (ElementNotAvailableException) { }
        }
        return found;
    }

    static string ValueOf(AutomationElement el)
    {
        object p;
        if (el.Current.IsPassword) return null;
        if (el.TryGetCurrentPattern(ValuePattern.Pattern, out p)) return ((ValuePattern)p).Current.Value;
        return null;
    }

    static Dictionary<string, object> Describe(AutomationElement el, int n)
    {
        var c = el.Current;
        var d = new Dictionary<string, object> {
            { "n", n }, { "role", c.ControlType.ProgrammaticName.Replace("ControlType.", "").ToLowerInvariant() },
            { "name", c.Name }, { "rect", Box(c.BoundingRectangle) },
        };
        if (!c.IsEnabled) d["disabled"] = true;
        if (c.IsPassword) d["password"] = true; // never its value
        else
        {
            string v = ValueOf(el);
            if (!string.IsNullOrEmpty(v)) d["value"] = v.Length > 200 ? v.Substring(0, 200) + "…" : v;
        }
        return d;
    }

    static Dictionary<string, object> Ui(Win w)
    {
        var texts = new List<string>();
        var els = Walk(w, texts);
        var controls = new List<object>();
        for (int i = 0; i < els.Count; i++)
        {
            try { controls.Add(Describe(els[i], i + 1)); } catch (ElementNotAvailableException) { }
        }
        return new Dictionary<string, object> { { "ok", true }, { "window", Info(w) }, { "controls", controls }, { "texts", texts } };
    }

    // ---------- act ----------

    static volatile bool stopAsked;

    class Ctx
    {
        public Win W;
        public bool Confirmed;
        public List<string> Done = new List<string>();
        public List<AutomationElement> Controls;
        public bool ClickedSpot;
    }

    static string Str(Dictionary<string, object> s, string k)
    {
        object v; return s.TryGetValue(k, out v) && v != null ? Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture) : "";
    }

    static AutomationElement Target(Ctx c, Dictionary<string, object> s, string key)
    {
        string t = Str(s, key);
        int n;
        if (int.TryParse(t, out n))
        {
            if (n < 1 || n > c.Controls.Count) throw new Exception("não há o controlo " + n + ": lê a janela de novo (pc_look)");
            return c.Controls[n - 1];
        }
        string want = Fold(t);
        if (want.Length == 0) throw new Exception("falta dizer em que controlo");
        var exact = c.Controls.Where(e => Fold(e.Current.Name) == want).ToList();
        if (exact.Count > 1) throw new Exception("há " + exact.Count + " «" + t + "»: usa o número do controlo (pc_look)");
        if (exact.Count == 1) return exact[0];
        var part = c.Controls.Where(e => Fold(e.Current.Name).Contains(want)).ToList();
        if (part.Count == 1) return part[0];
        if (part.Count > 1) throw new Exception("«" + t + "» corresponde a " + part.Count + " controlos: usa o número");
        throw new NotFound("não encontrei «" + t + "» na janela");
    }

    class NotFound : Exception { public NotFound(string m) : base(m) { } }

    static string ocrScript; // ocr.ps1: text UI Automation can't see, read on the screen

    /// The last way to find a button: its words on the screen (Windows OCR). One place only.
    static void OcrClick(Ctx c, string text, int i)
    {
        if (Risky(text) && !c.Confirmed) throw new Exception("carregar em «" + text + "» precisa do sim do utilizador");
        var psi = new ProcessStartInfo("powershell.exe",
            "-NoProfile -ExecutionPolicy Bypass -File \"" + ocrScript + "\" -Hwnd " + c.W.H.ToInt64() + " -Text \"" + text.Replace("\"", "") + "\"");
        psi.UseShellExecute = false; psi.RedirectStandardOutput = true; psi.CreateNoWindow = true;
        psi.StandardOutputEncoding = Encoding.UTF8;
        string outText;
        using (var p = Process.Start(psi)) { outText = p.StandardOutput.ReadToEnd(); p.WaitForExit(30000); }
        var r = Json.Deserialize<Dictionary<string, object>>(outText.Trim());
        var found = r != null && r.ContainsKey("matches") ? r["matches"] as System.Collections.ArrayList : null;
        if (found == null || found.Count == 0) throw new Exception("não encontrei «" + text + "» na janela (nem no ecrã)");
        if (found.Count > 1) throw new Exception("«" + text + "» aparece " + found.Count + " vezes no ecrã: diz qual");
        var m = (System.Collections.ArrayList)found[0];
        int x = Convert.ToInt32(m[0]), y = Convert.ToInt32(m[1]), w = Convert.ToInt32(m[2]), h = Convert.ToInt32(m[3]);
        int cx = x + w / 2, cy = y + h / 2;
        string off = HandsOffAt(cx, cy);
        if (off != null) throw new Exception("por cima disso está " + off + ": não carrego");
        Progress(new Dictionary<string, object> { { "ev", "step" }, { "i", i + 1 }, { "do", "click_text" }, { "rect", new[] { x, y, w, h } } });
        if (!BorrowCursor()) throw new Exception("estás a usar o rato: parei para não te atrapalhar");
        Bring(c.W);
        ClickAt(cx, cy);
        c.ClickedSpot = true;
        c.Done.Add("carreguei em «" + text + "» (lido no ecrã)");
    }

    static void Ring(AutomationElement el, int i, string what)
    {
        Progress(new Dictionary<string, object> { { "ev", "step" }, { "i", i + 1 }, { "do", what }, { "rect", Box(el.Current.BoundingRectangle) } });
    }

    /// Click a control: its own action when it has one, else the real cursor at its centre.
    static void Press(Ctx c, AutomationElement el, int i)
    {
        string name = el.Current.Name;
        if (Risky(name) && !c.Confirmed) throw new Exception("carregar em «" + name + "» precisa do sim do utilizador");
        var r = el.Current.BoundingRectangle;
        int cx = (int)(r.X + r.Width / 2), cy = (int)(r.Y + r.Height / 2);
        string off = r.IsEmpty ? null : HandsOffAt(cx, cy);
        if (off != null) throw new Exception("por cima disso está " + off + ": não carrego");
        Ring(el, i, "click");
        object p;
        if (el.TryGetCurrentPattern(InvokePattern.Pattern, out p)) ((InvokePattern)p).Invoke();
        else if (el.TryGetCurrentPattern(TogglePattern.Pattern, out p)) ((TogglePattern)p).Toggle();
        else if (el.TryGetCurrentPattern(SelectionItemPattern.Pattern, out p)) ((SelectionItemPattern)p).Select();
        else if (el.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out p)) ((ExpandCollapsePattern)p).Expand();
        else
        {
            if (r.IsEmpty) throw new Exception("«" + name + "» não está visível");
            if (!BorrowCursor()) throw new Exception("estás a usar o rato: parei para não te atrapalhar");
            Bring(c.W);
            ClickAt(cx, cy);
            c.ClickedSpot = true;
        }
        c.Done.Add("carreguei em «" + name + "»");
    }

    static bool Editable(AutomationElement el)
    {
        object p;
        if (el.TryGetCurrentPattern(ValuePattern.Pattern, out p) && !((ValuePattern)p).Current.IsReadOnly) return true;
        var t = el.Current.ControlType;
        return t == ControlType.Edit || t == ControlType.Document;
    }

    static void Fill(Ctx c, AutomationElement el, string value, int i)
    {
        if (el.Current.IsPassword) throw new Exception("não escrevo palavras-passe: escreve-a tu");
        if (!Editable(el)) throw new Exception("«" + el.Current.Name + "» não é um campo de texto");
        Ring(el, i, "fill");
        string before = ValueOf(el);
        object p;
        bool set = false;
        if (el.TryGetCurrentPattern(ValuePattern.Pattern, out p) && !((ValuePattern)p).Current.IsReadOnly)
        {
            try { ((ValuePattern)p).SetValue(value); set = true; } catch (InvalidOperationException) { }
        }
        if (!set)
        {
            Bring(c.W);
            el.SetFocus();
            PressKeys("ctrl+a");
            TypeText(value);
        }
        Thread.Sleep(80);
        string verdict = TypeVerdict(before, ValueOf(el), value);
        string label = "«" + el.Current.Name + "»";
        if (verdict == "Dropped") throw new Exception("escrevi em " + label + " mas o campo não ficou com o texto");
        c.Done.Add(verdict == "Took" ? "escrevi em " + label : "escrevi em " + label + " (não consegui confirmar: vê o ecrã)");
    }

    static void Choose(Ctx c, AutomationElement el, string option, int i)
    {
        if (Risky(option) && !c.Confirmed) throw new Exception("escolher «" + option + "» precisa do sim do utilizador");
        Ring(el, i, "choose");
        object p;
        if (el.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out p)) { ((ExpandCollapsePattern)p).Expand(); Thread.Sleep(200); }
        string want = Fold(option);
        var items = el.FindAll(TreeScope.Descendants, new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.ListItem));
        foreach (AutomationElement it in items)
        {
            if (Fold(it.Current.Name) != want && !Fold(it.Current.Name).StartsWith(want)) continue;
            if (it.TryGetCurrentPattern(SelectionItemPattern.Pattern, out p)) ((SelectionItemPattern)p).Select();
            else if (it.TryGetCurrentPattern(InvokePattern.Pattern, out p)) ((InvokePattern)p).Invoke();
            if (el.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out p)) ((ExpandCollapsePattern)p).Collapse();
            c.Done.Add("escolhi «" + it.Current.Name + "» em «" + el.Current.Name + "»");
            return;
        }
        throw new Exception("«" + el.Current.Name + "» não tem a opção «" + option + "»");
    }

    static void Step(Ctx c, Dictionary<string, object> s, string what, int i)
    {
        switch (what)
        {
            case "click":
                Press(c, Target(c, s, "target"), i);
                break;
            case "click_text":
            {
                AutomationElement el;
                try { el = Target(c, s, "text"); }
                catch (NotFound) { if (ocrScript == null) throw; OcrClick(c, Str(s, "text"), i); break; }
                Press(c, el, i);
                break;
            }
            case "fill":
                Fill(c, Target(c, s, "target"), Str(s, "value"), i);
                break;
            case "choose":
                Choose(c, Target(c, s, "target"), Str(s, "option"), i);
                break;
            case "focus":
            {
                var el = Target(c, s, "target"); Ring(el, i, what); el.SetFocus();
                c.Done.Add("pus o foco em «" + el.Current.Name + "»");
                break;
            }
            case "set":
            {
                var el = Target(c, s, "target"); Ring(el, i, what);
                string v = Str(s, "value").ToLowerInvariant();
                object p;
                double num;
                if (el.TryGetCurrentPattern(TogglePattern.Pattern, out p))
                {
                    var tp = (TogglePattern)p;
                    bool want = v == "on" || v == "true" || v == "1" || v == "sim";
                    if ((tp.Current.ToggleState == ToggleState.On) != want) tp.Toggle();
                }
                else if (el.TryGetCurrentPattern(RangeValuePattern.Pattern, out p) && double.TryParse(v, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out num))
                    ((RangeValuePattern)p).SetValue(num);
                else throw new Exception("«" + el.Current.Name + "» não se liga nem tem valor");
                c.Done.Add("pus «" + el.Current.Name + "» em " + v);
                break;
            }
            case "scroll":
            {
                string dir = Str(s, "direction").ToLowerInvariant();
                int amount = Math.Max(1, Math.Min(10, (int)Convert.ToDouble(Str(s, "amount") == "" ? "3" : Str(s, "amount"), System.Globalization.CultureInfo.InvariantCulture)));
                RECT r; GetWindowRect(c.W.H, out r);
                if (!BorrowCursor()) throw new Exception("estás a usar o rato: parei para não te atrapalhar");
                SetCursorPos((r.L + r.R) / 2, (r.T + r.B) / 2);
                var m = Mouse(dir == "left" || dir == "right" ? 0x1000u /* HWHEEL */ : 0x0800u /* WHEEL */);
                int sign = dir == "up" || dir == "right" ? 1 : -1;
                m.u.mi.data = (uint)(sign * 120 * amount);
                Send(new[] { m });
                c.Done.Add("desci/subi a página");
                break;
            }
            case "type":
            {
                AutomationElement f = null;
                try { f = AutomationElement.FocusedElement; } catch { }
                bool ok = (f != null && Editable(f) && !f.Current.IsPassword) || c.ClickedSpot;
                if (!ok) throw new Exception("o foco não está num campo de texto: não escrevo às cegas");
                if (f != null && f.Current.IsPassword) throw new Exception("não escrevo palavras-passe: escreve-a tu");
                Bring(c.W);
                TypeText(Str(s, "text"));
                c.Done.Add("escrevi o texto");
                break;
            }
            case "key":
            {
                string keys = Str(s, "keys");
                if (Risky(keys) && !c.Confirmed) throw new Exception("a tecla «" + keys + "» precisa do sim do utilizador");
                if (!BorrowCursor()) throw new Exception("estás a usar o teclado: parei para não te atrapalhar");
                Bring(c.W);
                if (!PressKeys(keys)) throw new Exception("não conheço a tecla «" + keys + "»");
                c.Done.Add("carreguei em " + keys);
                break;
            }
            case "click_at":
            {
                RECT r; GetWindowRect(c.W.H, out r);
                int x = r.L + (int)Convert.ToDouble(Str(s, "x"), System.Globalization.CultureInfo.InvariantCulture);
                int y = r.T + (int)Convert.ToDouble(Str(s, "y"), System.Globalization.CultureInfo.InvariantCulture);
                if (x < r.L || x > r.R || y < r.T || y > r.B) throw new Exception("esse ponto fica fora da janela");
                string off = HandsOffAt(x, y);
                if (off != null) throw new Exception("por cima disso está " + off + ": não carrego");
                Progress(new Dictionary<string, object> { { "ev", "step" }, { "i", i + 1 }, { "do", what }, { "rect", new[] { x - 12, y - 12, 24, 24 } } });
                if (!BorrowCursor()) throw new Exception("estás a usar o rato: parei para não te atrapalhar");
                Bring(c.W);
                ClickAt(x, y);
                c.ClickedSpot = true;
                c.Done.Add("carreguei num ponto da janela");
                break;
            }
            case "wait":
            {
                int ms = 500;
                int.TryParse(Str(s, "ms"), out ms);
                Thread.Sleep(Math.Max(0, Math.Min(5000, ms)));
                break;
            }
            default:
                throw new Exception("não sei fazer «" + what + "»");
        }
        if (what != "type" && what != "key" && what != "wait" && what != "click_at" && what != "click" && what != "click_text")
            c.ClickedSpot = false;
    }

    static void Act(Dictionary<string, object> plan)
    {
        var steps = plan.ContainsKey("steps") ? plan["steps"] as System.Collections.ArrayList : null;
        if (steps == null || steps.Count == 0) Fail("o plano não tem passos", null);
        if (steps.Count > MAX_STEPS) Fail("no máximo " + MAX_STEPS + " passos de cada vez", null);
        Win w = Resolve(Str(plan, "window"));
        if (w == null) Fail("não encontrei a janela «" + Str(plan, "window") + "»", null);
        string off = HandsOff(w.App, w.Title);
        if (off != null) Fail("não mexo em " + off + ": é uma das aplicações em que nunca toco", null);
        var c = new Ctx { W = w, Confirmed = plan.ContainsKey("confirmed") && plan["confirmed"] is bool && (bool)plan["confirmed"] };
        c.Controls = Walk(w, null);
        Progress(new Dictionary<string, object> { { "ev", "start" }, { "window", Info(w) }, { "steps", steps.Count } });
        ourInputAt = LastInputTick();
        for (int i = 0; i < steps.Count; i++)
        {
            var s = steps[i] as Dictionary<string, object>;
            string what = s == null ? "" : Str(s, "do");
            if (stopAsked) Fail("parei a pedido do utilizador", c.Done);
            if (LastInputTick() > ourInputAt + 150) Fail("paraste-me (mexeste no rato ou no teclado): continuo se me pedires", c.Done);
            if (what != "wait")
            {
                string front = FrontHandsOff();
                if (front != null) Fail(front + " passou para a frente: parei, nunca mexo lá", c.Done);
            }
            try { Step(c, s, what, i); }
            catch (Exception e) { Fail("passo " + (i + 1) + ": " + e.Message, c.Done); }
            if (what == "click" || what == "click_text" || what == "key" || what == "choose")
            {
                Thread.Sleep(250);
                c.Controls = Walk(w, null); // the window may have changed
            }
            ourInputAt = LastInputTick();
        }
        var res = Ui(w);
        res["done"] = c.Done;
        Out(res);
    }
}
