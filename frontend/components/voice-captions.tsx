"use client";

/** What was just said in a voice conversation: you (small, grey) and the assistant. */

import type { Voice } from "@/hooks/use-voice";

export function VoiceCaptions({ voice }: { voice: Voice }) {
  const { user, assistant } = voice.captions;
  if (voice.status === "connecting") return <p className="text-sm text-muted-foreground">A ligar ao Jarvis...</p>;
  if (!user && !assistant) return <p className="text-sm text-muted-foreground">Fala à vontade, estou a ouvir.</p>;
  return (
    <div className="w-full space-y-1.5 text-center">
      {user && <p className="line-clamp-2 text-sm text-muted-foreground">{user}</p>}
      {assistant && <p className="line-clamp-4 text-lg leading-snug text-foreground/90">{assistant}</p>}
    </div>
  );
}
