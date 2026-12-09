/**
 * The day's brief, as the user wants it (Definições → O meu dia, and on the page itself): the sections and their order, the weather's city, the holidays'
 * country, how it calls the user, and whether the voice gets a spoken form.
 */

import { ArrowDown, ArrowUp } from "lucide-react";
import { useEffect, useState } from "react";

import { BRIEF_SECTIONS, type BriefPrefs, type BriefSectionKey } from "../../api/types";
import { messageOf } from "../../core/errors";
import { useApp } from "./app-shell";
import { field } from "./page-frame";
import { Button } from "./ui/button";

const NAMES: Record<BriefSectionKey, string> = {
  agenda: "Agenda de hoje",
  attention: "À tua espera",
  inbox: "Email por ler",
  tasks: "Tarefas",
  reminders: "Lembretes",
  weather: "Tempo",
};

/** `onClose` absent (Definições): no Cancelar, and no frame around it. */
export function BriefPrefsPanel({ onSaved, onClose }: { onSaved: () => void; onClose?: () => void }) {
  const { api } = useApp();
  const [prefs, setPrefs] = useState<BriefPrefs | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getSettings().then((s) => setPrefs(s.brief), (e) => setError(messageOf(e)));
  }, [api]);

  if (!prefs) return error ? <p className="mb-4 text-sm text-destructive">{error}</p> : null;
  const set = (changes: Partial<BriefPrefs>) => setPrefs({ ...prefs, ...changes });
  // the chosen ones in their order, then the others
  const order = [...prefs.sections, ...BRIEF_SECTIONS.filter((s) => !prefs.sections.includes(s))];
  const move = (key: BriefSectionKey, by: number) => {
    const list = [...prefs.sections];
    const i = list.indexOf(key);
    const j = i + by;
    if (i < 0 || j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    set({ sections: list });
  };

  async function save() {
    setError("");
    try {
      await api.patchSettings({ brief: { ...prefs!, city: prefs!.city.trim(), country: prefs!.country.trim().toUpperCase() || "AO" } });
      onSaved();
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <section className={onClose ? "mb-6 rounded-xl border border-brand/30 bg-brand/5 p-4 text-sm" : "text-sm"}>
      <h2 className="mb-3 font-medium">Preferências do resumo</h2>
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <label className="grid gap-1">
          <span className="text-xs text-muted-foreground">Cidade (o tempo)</span>
          <input className={field} value={prefs.city} onChange={(e) => set({ city: e.target.value })} placeholder="Luanda" />
        </label>
        <label className="grid gap-1">
          <span className="text-xs text-muted-foreground">País (os feriados)</span>
          <input className={field} value={prefs.country} maxLength={2} onChange={(e) => set({ country: e.target.value })} placeholder="AO" />
        </label>
        <label className="grid gap-1">
          <span className="text-xs text-muted-foreground">Como te chamo</span>
          <input className={field} value={prefs.call_me} onChange={(e) => set({ call_me: e.target.value })} placeholder={api.user.name.split(" ")[0]} />
        </label>
      </div>
      <p className="mb-1 text-xs text-muted-foreground">Secções, por esta ordem</p>
      <ul className="mb-3 space-y-1">
        {order.map((key) => {
          const on = prefs.sections.includes(key);
          return (
            <li key={key} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={on}
                onChange={() => set({ sections: on ? prefs.sections.filter((s) => s !== key) : [...prefs.sections, key] })}
              />
              <span className={on ? "" : "text-muted-foreground"}>{NAMES[key]}</span>
              {on && (
                <span className="ml-auto flex gap-1">
                  <button title="Subir" onClick={() => move(key, -1)} className="text-muted-foreground hover:text-foreground">
                    <ArrowUp className="size-3.5" />
                  </button>
                  <button title="Descer" onClick={() => move(key, 1)} className="text-muted-foreground hover:text-foreground">
                    <ArrowDown className="size-3.5" />
                  </button>
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <label className="mb-4 flex items-center gap-2">
        <input type="checkbox" checked={prefs.spoken} onChange={(e) => set({ spoken: e.target.checked })} />
        Preparar também a versão falada (para «Ouvir» e para a voz)
      </label>
      {error && <p className="mb-2 text-destructive">{error}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => void save()}>
          {onClose ? "Guardar e refazer o resumo" : "Guardar"}
        </Button>
        {onClose && (
          <Button size="sm" variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
        )}
      </div>
    </section>
  );
}
