"use client";

/**
 * The brief's card while the voice tells it (daily_brief by voice: the morning's or the
 * end of the day's): the sections, as on O meu dia, over the page until closed.
 */

import { X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { SectionCard } from "@/components/today-page";
import { api, type DailyBrief } from "@/lib/api";

export function BriefCard({ kind, onClose }: { kind: "day" | "evening"; onClose: () => void }) {
  const [brief, setBrief] = useState<DailyBrief | null>(null);
  useEffect(() => {
    api<DailyBrief>(kind === "evening" ? "/me/brief/evening" : "/me/brief").then(setBrief, () => onClose());
  }, [kind, onClose]);
  if (!brief) return null;
  return (
    <div className="fixed right-4 bottom-4 z-40 max-h-[70vh] w-[min(26rem,calc(100vw-2rem))] overflow-auto rounded-2xl border border-border bg-background p-3 shadow-xl">
      <div className="mb-2 flex items-center justify-between">
        <Link href="/hoje" className="text-sm font-medium hover:underline">
          {kind === "evening" ? "Fecho do dia" : "O meu dia"}
        </Link>
        <button onClick={onClose} aria-label="Fechar" className="rounded p-1 hover:bg-accent">
          <X className="size-4" />
        </button>
      </div>
      <div className="grid gap-2">
        {brief.sections.map((s) => (
          <SectionCard key={s.key} section={s} />
        ))}
        {!brief.sections.length && <p className="text-sm text-muted-foreground">Nada à tua espera.</p>}
      </div>
    </div>
  );
}
