/**
 * The reminders that came due, told while the page is open: every 30 seconds the due ones are
 * taken (each told once: brief/reminders.ts marks it) and shown in the corner until dismissed.
 * With the page closed nobody is told (a Power Automate flow on BaioReminders can do it later).
 */

import { Bell, X } from "lucide-react";
import { useEffect, useState } from "react";

import type { Reminder } from "../../brief/reminders";
import { Link } from "../lib/router";
import { useApp } from "./app-shell";

const EVERY_MS = 30_000;

export function ReminderNotices() {
  const { api } = useApp();
  const [shown, setShown] = useState<Reminder[]>([]);

  useEffect(() => {
    let stopped = false;
    const check = () =>
      api.takeDueReminders().then(
        (due) => !stopped && due.length && setShown((s) => [...s, ...due]),
        () => undefined, // try again next time
      );
    void check();
    const timer = window.setInterval(check, EVERY_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [api]);

  if (!shown.length) return null;
  const dismiss = (id: string) => setShown((s) => s.filter((r) => r.id !== id));
  return (
    <div className="absolute top-3 right-3 z-40 flex w-80 max-w-[calc(100%-1.5rem)] flex-col gap-2" role="status" aria-live="polite">
      {shown.map((r) => (
        <div key={r.id} className="flex items-start gap-3 rounded-xl border border-brand/40 bg-card px-4 py-3 text-sm shadow-lg shadow-black/30">
          <Bell className="mt-0.5 size-4 shrink-0 text-brand" />
          <div className="min-w-0 flex-1">
            <p className="font-medium">{r.text}</p>
            <p className="text-xs text-muted-foreground">
              Lembrete das {new Date(r.due_at).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" })}
              {r.chat_id && (
                <>
                  {" · "}
                  <Link href={`/chat/${r.chat_id}`} className="underline" onClick={() => dismiss(r.id)}>
                    abrir a conversa
                  </Link>
                </>
              )}
            </p>
          </div>
          <button title="Fechar" onClick={() => dismiss(r.id)} className="text-muted-foreground hover:text-foreground">
            <X className="size-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
