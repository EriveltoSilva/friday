"use client";

/**
 * My settings: how the voice works (Gemini Live, the local classic voice,
 * or Live with the classic one when it fails), the wake word (desktop only,
 * off unless I turn it on) and whether the BAIO proposes procedures it
 * learned, for me to validate; background agents, routines and connections
 * (settings-work.tsx). Every change is saved right away.
 */

import { useEffect, useState } from "react";

import { field, PageFrame } from "@/components/page-frame";
import { api, patch, type LiveVoice, type UserSettings } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Section, Toggle } from "@/components/settings-parts";
import { WorkSettings } from "@/components/settings-work";
import { Button } from "@/components/ui/button";
import { lastError } from "@/lib/common/errors.ts";

const VOICE_MODES: { id: UserSettings["voice_mode"]; label: string; detail: string }[] = [
  { id: "auto", label: "Automático", detail: "Gemini Live; se falhar, propõe a voz local." },
  { id: "live", label: "Gemini Live", detail: "A voz mais natural, pela Google." },
  { id: "classic", label: "Voz local", detail: "Sem Google: transcrição e voz no servidor do banco." },
];

export function SettingsPage() {
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [voices, setVoices] = useState<LiveVoice[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api<UserSettings>("/me/settings").then(
      (s) => {
        setSettings(s);
        setName(s.wake_name);
      },
      (e) => setError(e instanceof Error ? e.message : String(e)),
    );
    api<LiveVoice[]>("/voice/voices").then(setVoices, () => setVoices([]));
  }, []);

  async function change(body: Partial<UserSettings>) {
    setError("");
    setSaved(false);
    try {
      const s = await patch<UserSettings>("/me/settings", body);
      setSettings(s);
      setName(s.wake_name);
      setSaved(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (settings) setName(settings.wake_name);
    }
  }

  return (
    <PageFrame
      title="Definições"
      actions={saved && <span className="text-xs text-muted-foreground">Guardado</span>}
    >
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      {settings && (
        <div className="space-y-10">
          <Section title="Voz">
            <div className="grid gap-2 sm:grid-cols-3">
              {VOICE_MODES.map((m) => (
                <button
                  key={m.id}
                  onClick={() => void change({ voice_mode: m.id })}
                  className={cn(
                    "rounded-xl border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                    settings.voice_mode === m.id ? "border-brand/60 bg-brand/5" : "border-border",
                  )}
                >
                  <div className="text-sm font-medium">{m.label}</div>
                  <div className="mt-0.5 text-xs text-muted-foreground">{m.detail}</div>
                </button>
              ))}
            </div>
            {voices.length > 0 && (
              <label className="mt-4 block space-y-1.5">
                <span className="text-sm text-muted-foreground">Voz do Gemini Live</span>
                <select
                  className={cn(field, "max-w-80")}
                  value={settings.voice_name}
                  onChange={(e) => void change({ voice_name: e.target.value })}
                >
                  <option value="">A do servidor (por omissão)</option>
                  {voices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.id} · {v.style}
                      {v.jarvis ? " · a voz do Jarvis do Eric" : ""}
                    </option>
                  ))}
                </select>
                <span className="block text-xs text-muted-foreground">
                  Vale na próxima conversa por voz, na web e no desktop. A voz local usa sempre a mesma voz portuguesa.
                </span>
              </label>
            )}
          </Section>

          <Section title="Palavra de ativação">
            <Toggle
              label={`Ouvir "Olá ${settings.wake_name}"`}
              detail="Só na app de desktop. O microfone fica à escuta no teu PC, sem enviar nada até ouvir o nome."
              checked={settings.wake_word}
              onChange={(wake_word) => void change({ wake_word })}
            />
            <label className="mt-4 block space-y-1.5">
              <span className="text-sm text-muted-foreground">Nome a que responde</span>
              <input
                className={cn(field, "max-w-60")}
                value={name}
                maxLength={20}
                onChange={(e) => setName(e.target.value)}
                onBlur={() => name.trim() !== settings.wake_name && void change({ wake_name: name.trim() })}
                onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
              />
              <span className="block text-xs text-muted-foreground">De 4 a 20 letras, sem espaços.</span>
            </label>
          </Section>

          <Section title="Ajuda">
            <CopyLastError />
          </Section>

          <Section title="Procedimentos">
            <Toggle
              label="Aprender procedimentos"
              detail="Depois de um pedido com vários passos, o BAIO pode propor guardar como se faz. Só fica guardado se validares."
              checked={settings.learn_skills}
              onChange={(learn_skills) => void change({ learn_skills })}
            />
          </Section>

          <WorkSettings settings={settings} change={change} />
        </div>
      )}
    </PageFrame>
  );
}

/** The last error the user saw (masked: lib/common/errors.ts), to paste in a support request. */
function CopyLastError() {
  const [state, setState] = useState<"" | "copied" | "none">("");
  const copy = async () => {
    const text = lastError("BAIO web");
    if (!text) return setState("none");
    await navigator.clipboard.writeText(text);
    setState("copied");
  };
  return (
    <div className="flex items-center gap-3">
      <Button variant="outline" size="sm" onClick={() => void copy()}>
        Copiar último erro
      </Button>
      <span className="text-xs text-muted-foreground">
        {state === "copied"
          ? "Copiado: cola-o no pedido de ajuda."
          : state === "none"
            ? "Não houve erros."
            : "Sem chaves, emails nem números de conta."}
      </span>
    </div>
  );
}
