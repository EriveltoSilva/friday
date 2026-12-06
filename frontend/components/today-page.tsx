"use client";

/**
 * O meu dia (/hoje): the day's brief in cards, one per section, each point with
 * what can be done about it; "Ouvir" reads the spoken form out loud; "Atualizar"
 * makes it again. Below, everything running or that ran on my behalf (Atividade)
 * and the days before. The same brief the BAIO tells when asked "briefing" or
 * "o que tenho hoje?", by text or by voice.
 */

import {
  AlertTriangle,
  Bell,
  Bot,
  CalendarDays,
  CheckCheck,
  CloudSun,
  ExternalLink,
  Hourglass,
  ListTodo,
  Mail,
  Moon,
  Newspaper,
  RefreshCw,
  Square,
  Sunrise,
  Volume2,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Markdown } from "@/components/markdown";
import { PageFrame } from "@/components/page-frame";
import { Button } from "@/components/ui/button";
import {
  type Activity,
  type ActivityItem,
  api,
  type BriefItem,
  type BriefSection,
  type BriefSectionKey,
  type DailyBrief,
} from "@/lib/api";
import { canSpeak, speak, stopSpeaking } from "@/lib/speech";
import { cn } from "@/lib/utils";

const ICONS: Record<BriefSectionKey, React.ComponentType<{ className?: string }>> = {
  attention: Hourglass,
  baio: Bot,
  reminders: Bell,
  weather: CloudSun,
  news: Newspaper,
  agenda: CalendarDays,
  inbox: Mail,
  tasks: ListTodo,
  done: CheckCheck,
  tomorrow: Moon,
  first: Sunrise,
};

interface Summary {
  day: string;
  status: string;
  items: number;
  updated_at: string;
}

export function TodayPage() {
  const [brief, setBrief] = useState<DailyBrief | null>(null);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [history, setHistory] = useState<Summary[]>([]);
  const [busy, setBusy] = useState(true);
  const [speaking, setSpeaking] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async (path: string) => {
    setBusy(true);
    setError("");
    try {
      setBrief(await api<DailyBrief>(path));
      api<Summary[]>("/me/brief/history").then(setHistory, () => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    api<DailyBrief>("/me/brief")
      .then(setBrief, (e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
    api<Summary[]>("/me/brief/history").then(setHistory, () => {});
    api<Activity>("/me/activity").then(setActivity, () => {});
    return stopSpeaking;
  }, []);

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

  const today = history[0]?.day;
  return (
    <PageFrame
      title="O meu dia"
      actions={
        <>
          {canSpeak() && brief && (
            <Button variant="ghost" size="sm" onClick={listen}>
              {speaking ? <Square className="size-4" /> : <Volume2 className="size-4" />}
              {speaking ? "Parar" : "Ouvir o resumo"}
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => void load(brief?.kind === "evening" ? "/me/brief" : "/me/brief/evening")}
          >
            {brief?.kind === "evening" ? <Sunrise className="size-4" /> : <Moon className="size-4" />}
            {brief?.kind === "evening" ? "Resumo da manhã" : "Fecho do dia"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => void load(brief?.kind === "evening" ? "/me/brief/evening?refresh=true" : "/me/brief?refresh=true")}
          >
            <RefreshCw className={cn("size-4", busy && "animate-spin")} />
            Atualizar
          </Button>
        </>
      }
    >
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      {!brief && busy && <p className="text-sm text-muted-foreground">A preparar o teu dia…</p>}
      {brief && (
        <>
          {brief.day !== today && today && (
            <p className="mb-3 text-xs text-muted-foreground">
              Resumo de {brief.day}.{" "}
              <button className="underline" onClick={() => void load("/me/brief")}>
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
              <p className="text-sm text-muted-foreground">Hoje não há nada à tua espera.</p>
            )}
          </div>
          <p className="mt-2 text-right text-[11px] text-muted-foreground">
            Feito às {new Date(brief.updated_at).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" })}
            {brief.model ? "" : " · sem modelo, a partir dos factos"}
          </p>
        </>
      )}

      {activity && <ActivityPanel activity={activity} />}

      {history.length > 1 && (
        <section className="mt-8">
          <h2 className="mb-2 text-sm font-medium">Dias anteriores</h2>
          <div className="flex flex-wrap gap-2">
            {history.slice(1).map((h) => (
              <button
                key={h.day}
                onClick={() => void load(`/me/brief/days/${h.day}`)}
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
  const Icon = ICONS[section.key] ?? Bot;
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
          <AlertTriangle className="size-3.5" />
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
        <div className={cn(item.important && "text-foreground")}>{item.title}</div>
        {item.detail && (
          <div className="mt-0.5 line-clamp-3 text-xs font-normal whitespace-pre-line text-muted-foreground">
            {item.detail}
          </div>
        )}
      </div>
      {item.action && <ItemAction action={item.action} />}
    </li>
  );
}

function ItemAction({ action }: { action: NonNullable<BriefItem["action"]> }) {
  const style = "shrink-0 rounded-md border border-border px-2 py-0.5 text-xs font-normal hover:bg-accent";
  if (action.kind === "open_url")
    return (
      <a href={action.target} target="_blank" rel="noreferrer" className={cn(style, "flex items-center gap-1")}>
        {action.label} <ExternalLink className="size-3" />
      </a>
    );
  const href =
    action.kind === "open_chat"
      ? `/chat/${action.target}`
      : action.kind === "open_skills"
        ? "/procedimentos"
        : "/definicoes";
  return (
    <Link href={href} className={style}>
      {action.label}
    </Link>
  );
}

const GROUPS: [keyof Activity, string][] = [
  ["waiting", "À tua espera"],
  ["running", "A correr agora"],
  ["upcoming", "A seguir"],
  ["recent", "Acabou nas últimas 24 horas"],
  ["errors", "Falhou nas últimas 24 horas"],
];

/** Atividade: everything running, or that ran, on my behalf. */
function ActivityPanel({ activity }: { activity: Activity }) {
  const groups = GROUPS.filter(([key]) => activity[key].length);
  return (
    <section className="mt-8">
      <h2 className="mb-2 text-sm font-medium">Atividade</h2>
      {!groups.length && <p className="text-sm text-muted-foreground">Nada a correr em teu nome.</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {groups.map(([key, title]) => (
          <div key={key} className="rounded-xl border border-border p-3">
            <h3 className={cn("mb-1.5 text-xs font-medium", key === "errors" && "text-destructive")}>{title}</h3>
            <ul className="space-y-1">
              {activity[key].map((a) => (
                <ActivityRow key={a.id} item={a} />
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

function ActivityRow({ item }: { item: ActivityItem }) {
  const when = item.at
    ? new Date(item.at).toLocaleString("pt-PT", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
    : "";
  const body = (
    <span className="flex gap-2 text-xs">
      <span className="min-w-0 flex-1 truncate" title={item.detail || item.title}>
        {item.title}
      </span>
      <span className="shrink-0 text-muted-foreground tabular-nums">{when}</span>
    </span>
  );
  return (
    <li>
      {item.chat_id ? (
        <Link href={`/chat/${item.chat_id}`} className="block rounded px-1 hover:bg-accent">
          {body}
        </Link>
      ) : (
        <span className="block px-1">{body}</span>
      )}
    </li>
  );
}
