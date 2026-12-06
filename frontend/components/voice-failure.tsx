"use client";

/**
 * The voice conversation failed: why, in one line, and the ways out. Carry on in
 * text (the composer is right there) or switch to the classic voice (local speech
 * recognition + the text agent + a local voice, no Google), saved in the settings.
 * Without a microphone the classic voice can't help either, so only text is offered.
 */

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import type { Voice } from "@/hooks/use-voice";
import { patch } from "@/lib/api";

export function VoiceFailureCard({ voice, onText }: { voice: Voice; onText?: () => void }) {
  const [switched, setSwitched] = useState(false);
  const { dismiss, error } = voice;
  // after switching, a moment to read it, then the card goes (the next try clears it too)
  useEffect(() => {
    if (!switched) return;
    const t = window.setTimeout(() => {
      dismiss();
      setSwitched(false);
    }, 4000);
    return () => window.clearTimeout(t);
  }, [switched, dismiss]);
  if (!error) return null;
  if (!voice.failure) return <p className="mb-2 text-center text-sm text-muted-foreground">{voice.error}</p>;

  const classic = async () => {
    await patch("/me/settings", { voice_mode: "classic" }).catch(() => {});
    setSwitched(true);
  };
  return (
    <div role="alert" className="relative mb-3 rounded-2xl border border-destructive/30 bg-destructive/5 px-4 py-3 pr-9 text-sm">
      <button
        type="button"
        aria-label="Fechar"
        onClick={dismiss}
        className="absolute right-3 top-2.5 text-muted-foreground hover:text-foreground"
      >
        ✕
      </button>
      {switched ? (
        <p className="text-muted-foreground">Modo clássico escolhido: carrega no microfone para falar.</p>
      ) : (
        <p className="font-medium text-destructive">{error}</p>
      )}
      {!switched && (
        <div className="mt-2 flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              voice.dismiss();
              onText?.();
            }}
          >
            Continuar por texto
          </Button>
          {voice.failure !== "mic" && voice.mode !== "classic" && (
            <Button size="sm" variant="outline" onClick={() => void classic()}>
              Mudar para o modo clássico
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
