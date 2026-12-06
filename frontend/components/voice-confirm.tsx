"use client";

/**
 * An action asked for by voice waits for the user's yes: what it will do, and
 * Aprovo / Nego. Saying it works too ("eu aprovo", "eu nego").
 */

import { ShieldQuestion } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { Voice } from "@/hooks/use-voice";

export function VoiceConfirmCard({ voice }: { voice: Voice }) {
  if (!voice.pending) return null;
  return (
    <div role="alertdialog" aria-label="Confirmar a ação" className="mb-3 rounded-2xl border border-brand/40 bg-brand/5 px-4 py-3 text-sm">
      <p className="flex items-start gap-2 font-medium">
        <ShieldQuestion className="mt-0.5 size-4 shrink-0 text-brand" />
        {voice.pending.what || "Uma ação espera pelo teu sim"}
      </p>
      <p className="mt-1 pl-6 text-xs text-muted-foreground">Diz «eu aprovo» ou «eu nego», ou carrega aqui.</p>
      <div className="mt-2 flex gap-2 pl-6">
        <Button size="sm" onClick={() => void voice.answer(true)}>
          Aprovo
        </Button>
        <Button size="sm" variant="outline" onClick={() => void voice.answer(false)}>
          Nego
        </Button>
      </div>
    </div>
  );
}
