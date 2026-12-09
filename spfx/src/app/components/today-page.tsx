/**
 * O meu dia (#/hoje): the day's brief in cards, one per section, each point with what can be done
 * about it; "Ouvir" reads the spoken form out loud; "Atualizar" makes it again; "Fecho do dia"
 * the end of the day. Below, the reminders (add, cancel), the days before and the preferences.
 * The same brief the BAIO tells when asked "bom dia" or "o que tenho hoje?", by text or by voice.
 */

import {
  AlertTriangle,
  Bell,
  CalendarDays,
  CheckCheck,
  CloudSun,
  ExternalLink,
  Hourglass,
  ListTodo,
  Mail,
  Moon,
  RefreshCw,
  Settings2,
  Square,
  Sunrise,
  Volume2,
  X,
} from "lucide-react";
import { type ComponentType, useCallback, useEffect, useState } from "react";

import type { Brief, BriefItem, BriefSection, BriefSummary } from "../../api/types";
import type { Reminder } from "../../brief/reminders";
import { messageOf } from "../../core/errors";
import { Link } from "../lib/router";
import { canSpeak, speak, stopSpeaking } from "../lib/speech";
import { cn } from "../lib/utils";
import { useApp } from "./app-shell";
import { BriefPrefsPanel } from "./brief-prefs";
import { Markdown } from "./markdown";
import { field, PageFrame } from "./page-frame";
import { Button } from "./ui/button";

const ICONS: Record<string, ComponentType<{ className?: string }>> = {
  attention: Hourglass,
  reminders: Bell,
  weather: CloudSun,
  agenda: CalendarDays,
  inbox: Mail,
  tasks: ListTodo,
  done: CheckCheck,
  tomorrow: Moon,
  first: Sunrise,
};

const hhmm = (iso: string): string => new Date(iso).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" });

export function TodayPage() {
  const { api } = useApp();
  const [brief, setBrief] = useState<Brief | null>(null);
  const [history, setHistory] = useState<BriefSummary[]>([]);
  const [busy, setBusy] = useState(true);
  const [speaking, setSpeaking] = useState(false);
  const [prefs, setPrefs] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(
    async (get: () => Promise<Brief>) => {
      setBusy(true);
      setError("");
      try {
        setBrief(await get());
        api.briefHistory().then(setHistory, () => undefined);
      } catch (e) {
        setError(messageOf(e));
      } finally {
        setBusy(false);
      }
    },
    [api],
  );

  useEffect(() => {
    void load(() => api.brief());
    return stopSpeaking;
  }, [api, load]);

  function listen() {
    if (speaking) {
      stopSpeaking();
      setSpeaking(false);
      return;
    }
    if (!brief) return;
    setSpeaking(true);
    speak(brief.spoken || brief.text, () => setSpeaking(false));
  }

  const evening = brief?.kind === "evening";
  const days = history.filter((h) => h.kind === "day");
  const todayIso = days[0]?.day;
  return (
    <PageFrame
      title="O meu dia"
      actions={
        <>
          {canSpeak() && brief && (
            <Button variant="ghost" size="sm" onClick={listen}>
              {speaking ? <Square className="size-4" /> : <Volume2 className="size-4" />}
              {speaking ? "Parar" : "Ouvir"}
            </Button>
          )}
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => void load(() => api.brief(evening ? "day" : "evening"))}>
            {evening ? <Sunrise className="size-4" /> : <Moon className="size-4" />}
            {evening ? "Resumo da manhã" : "Fecho do dia"}
          </Button>
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => void load(() => api.brief(brief?.kind ?? "day", true))}>
            <RefreshCw className={cn("size-4", busy && "animate-spin")} />
            Atualizar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setPrefs((p) => !p)} title="Preferências do resumo">
            <Settings2 className="size-4" />
          </Button>
        </>
      }
    >
      {prefs && (
        <BriefPrefsPanel
          onSaved={() => {
            setPrefs(false);
            void load(() => api.brief(brief?.kind ?? "day", true));
          }}
          onClose={() => setPrefs(false)}
        />
      )}
      {!api.hasGraph && (
        <p className="mb-3 text-xs text-muted-foreground">Sem acesso ao Microsoft 365 aqui: a agenda, o email e as tarefas não aparecem.</p>
      )}
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      {!brief && busy && <p className="text-sm text-muted-foreground">A preparar o teu dia…</p>}
      {brief && (
        <>
          {todayIso && brief.day !== todayIso && (
            <p className="mb-3 text-xs text-muted-foreground">
              Resumo de {brief.day}.{" "}
              <button className="underline" onClick={() => void load(() => api.brief())}>
                Voltar a hoje
              </button>
            </p>
          )}
          <div className="mb-5 text-sm">
            <Markdown content={brief.text.split("\n")[0]} />
          </div>
          <div className="grid gap-3">
            {brief.sections.map((s) => (
              <SectionCard key={s.key} section={s} />
            ))}
            {!brief.sections.length && (
              <p className="text-sm text-muted-foreground">{evening ? "Nada fica para amanhã." : "Hoje não há nada à tua espera."}</p>
            )}
          </div>
          <p className="mt-2 text-right text-[11px] text-muted-foreground">
            Feito às {hhmm(brief.updated_at)}
            {brief.model ? "" : " · sem modelo, a partir dos factos"}
          </p>
        </>
      )}

      <RemindersPanel />

      {days.length > 1 && (
        <section className="mt-8">
          <h2 className="mb-2 text-sm font-medium">Dias anteriores</h2>
          <div className="flex flex-wrap gap-2">
            {days.slice(1).map((h) => (
              <button
                key={h.day}
                onClick={() => void load(() => api.briefOfDay(h.day))}
                className="rounded-md border border-border px-2 py-1 text-xs hover:bg-accent"
              >
                {h.day} · {h.items} pontos
              </button>
            ))}
          </div>
        </section>
      )}
    </PageFrame>
  );
}

export function SectionCard({ section }: { section: BriefSection }) {
  const Icon = ICONS[section.key] ?? CalendarDays;
  return (
    <section className="rounded-xl border border-border p-4">
      <h2 className="mb-2 flex items-center gap-2 text-sm font-medium">
        <Icon className="size-4 text-brand" />
        {section.title}
      </h2>
      <ul className="space-y-2">
        {section.items.map((i) => (
          <Item key={i.id} item={i} />
        ))}
      </ul>
      {section.error && (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground">
          <AlertTriangle className="size-3.5 shrink-0" />
          {section.error}
        </p>
      )}
    </section>
  );
}

function Item({ item }: { item: BriefItem }) {
  return (
    <li className={cn("flex items-start gap-3 text-sm", item.important && "font-medium")}>
      {item.when && <span className="w-20 shrink-0 text-xs text-muted-foreground tabular-nums">{item.when}</span>}
      <div className="min-w-0 flex-1">
        <div>
          {item.title}
          {item.who && <span className="font-normal text-muted-foreground"> · {item.who}</span>}
        </div>
        {item.detail && <div className="mt-0.5 line-clamp-3 text-xs font-normal whitespace-pre-line text-muted-foreground">{item.detail}</div>}
      </div>
      {item.action && <ItemAction action={item.action} />}
    </li>
  );
}

function ItemAction({ action }: { action: NonNullable<BriefItem["action"]> }) {
  const style = "shrink-0 rounded-md border border-border px-2 py-0.5 text-xs font-normal hover:bg-accent";
  if (action.kind === "open_url") {
    return (
      <a href={action.target} target="_blank" rel="noreferrer" className={cn(style, "flex items-center gap-1")}>
        {action.label} <ExternalLink className="size-3" />
      </a>
    );
  }
  return (
    <Link href={`/chat/${action.target}`} className={style}>
      {action.label}
    </Link>
  );
}

/** The reminders still to tell, and a new one. */
function RemindersPanel() {
  const { api } = useApp();
  const [reminders, setReminders] = useState<Reminder[] | null>(null);
  const [text, setText] = useState("");
  const [when, setWhen] = useState("");
  const [error, setError] = useState("");

  const reload = useCallback(() => api.listReminders().then((r) => setReminders(r.filter((x) => !x.done_at)), () => setReminders([])), [api]);
  useEffect(() => {
    void reload();
  }, [reload]);

  async function add() {
    setError("");
    try {
      await api.addReminder(text, new Date(when));
      setText("");
      setWhen("");
      await reload();
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <section className="mt-8">
      <h2 className="mb-2 flex items-center gap-2 text-sm font-medium">
        <Bell className="size-4 text-brand" />
        Lembretes
      </h2>
      <p className="mb-2 text-xs text-muted-foreground">Avisam nesta página enquanto estiver aberta. Também os podes pedir ao BAIO: «lembra-me às 15h de…».</p>
      <ul className="mb-3 space-y-1">
        {reminders?.map((r) => (
          <li key={r.id} className="flex items-center gap-3 text-sm">
            <span className="w-28 shrink-0 text-xs text-muted-foreground tabular-nums">
              {new Date(r.due_at).toLocaleString("pt-PT", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}
            </span>
            <span className="min-w-0 flex-1 truncate">{r.text}</span>
            <button
              title="Cancelar"
              className="text-muted-foreground hover:text-foreground"
              onClick={() => void api.cancelReminder(r.id).then(reload)}
            >
              <X className="size-4" />
            </button>
          </li>
        ))}
        {reminders?.length === 0 && <li className="text-sm text-muted-foreground">Nenhum por avisar.</li>}
      </ul>
      <form
        className="flex flex-col gap-2 sm:flex-row"
        onSubmit={(e) => {
          e.preventDefault();
          void add();
        }}
      >
        <input className={field} placeholder="De que te hei de lembrar?" value={text} onChange={(e) => setText(e.target.value)} />
        <input className={cn(field, "sm:w-56")} type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
        <Button type="submit" size="sm" disabled={!text.trim() || !when} className="sm:self-center">
          Adicionar
        </Button>
      </form>
      {error && <p className="mt-2 text-sm text-destructive">{error}</p>}
    </section>
  );
}
