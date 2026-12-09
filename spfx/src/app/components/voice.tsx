/**
 * What a voice conversation shows (hooks/use-voice): what was just said, the action waiting
 * for a spoken yes, and why the conversation failed.
 */

import { ShieldQuestion, SkipForward } from "lucide-react";

import type { Voice } from "../hooks/use-voice";
import { Button } from "./ui/button";

/** You (small, grey) and the assistant; "Saltar" cuts what it is saying. */
export function VoiceCaptions({ voice, align = "center" }: { voice: Voice; align?: "center" | "left" }) {
  const { user, assistant } = voice.captions;
  const where = align === "left" ? "text-left" : "text-center";
  if (voice.status === "connecting") return <p className={`text-sm text-muted-foreground ${where}`}>A ligar o microfone...</p>;
  if (!user && !assistant) return <p className={`text-sm text-muted-foreground ${where}`}>Fala à vontade, estou a ouvir.</p>;
  return (
    <div className={`w-full space-y-1.5 ${where}`}>
      {user && <p className="line-clamp-2 text-sm text-muted-foreground">{user}</p>}
      {assistant && <p className="line-clamp-4 text-lg leading-snug text-foreground/90">{assistant}</p>}
      {voice.state === "speaking" && (
        <button onClick={voice.skip} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
          <SkipForward className="size-3" />
          Saltar
        </button>
      )}
    </div>
  );
}

/** An action asked for by voice waits for the user's yes: what it will do, and Aprovo / Nego. */
export function VoiceConfirmCard({ voice }: { voice: Voice }) {
  if (!voice.pending) return null;
  return (
    <div role="alertdialog" aria-label="Confirmar a ação" className="mb-3 rounded-2xl border border-brand/40 bg-brand/5 px-4 py-3 text-sm">
      <p className="flex items-start gap-2 font-medium">
        <ShieldQuestion className="mt-0.5 size-4 shrink-0 text-brand" />
        {voice.pending.label || "Uma ação espera pelo teu sim"}
      </p>
      <p className="mt-1 pl-6 text-xs text-muted-foreground">Diz «eu aprovo» ou «eu nego», ou carrega aqui.</p>
      <div className="mt-2 flex gap-2 pl-6">
        <Button size="sm" onClick={() => voice.answer(true)}>
          Aprovo
        </Button>
        <Button size="sm" variant="outline" onClick={() => voice.answer(false)}>
          Nego
        </Button>
      </div>
    </div>
  );
}

/** The conversation failed (or ended by itself): why, in one line, and carrying on in text. */
export function VoiceFailureCard({ voice }: { voice: Voice }) {
  if (!voice.error) return null;
  if (!voice.failure) return <p className="mb-2 text-center text-sm text-muted-foreground">{voice.error}</p>;
  return (
    <div role="alert" className="relative mb-3 rounded-2xl border border-destructive/30 bg-destructive/5 px-4 py-3 pr-9 text-sm">
      <button type="button" aria-label="Fechar" onClick={voice.dismiss} className="absolute top-2.5 right-3 text-muted-foreground hover:text-foreground">
        ✕
      </button>
      <p className="font-medium text-destructive">{voice.error}</p>
      <div className="mt-2">
        <Button
          size="sm"
          variant="outline"
          onClick={(e) => {
            voice.dismiss();
            e.currentTarget.closest(".baio-root")?.querySelector("textarea")?.focus();
          }}
        >
          Continuar por texto
        </Button>
      </div>
    </div>
  );
}
