// A small window for the hands helper's smoke test (smoke.mjs): a text field "Nome", a
// "Guardar" button that copies the field into the title, and an "Apagar tudo" button
// (risky: the helper must refuse it without the user's yes). Built with the same csc.
using System;
using System.Windows.Forms;

static class SmokeWindow
{
    [STAThread]
    static void Main()
    {
        var form = new Form { Text = "BAIO teste", Width = 420, Height = 200, TopMost = true };
        var box = new TextBox { Name = "Nome", AccessibleName = "Nome", Left = 20, Top = 20, Width = 360 };
        var save = new Button { Text = "Guardar", Left = 20, Top = 60, Width = 120 };
        save.Click += delegate { form.Text = "BAIO teste: " + box.Text; };
        var wipe = new Button { Text = "Apagar tudo", Left = 160, Top = 60, Width = 120 };
        wipe.Click += delegate { box.Text = ""; };
        var hint = new Label { Text = "Escreve o teu nome", Left = 20, Top = 105, Width = 200 };
        form.Controls.AddRange(new Control[] { box, save, wipe, hint });
        Application.Run(form);
    }
}
