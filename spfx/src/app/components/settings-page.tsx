/**
 * Definições (#/definicoes): the browser's voice that reads the answers and how fast, the
 * day's brief, and the last error to paste in a support request. Every change is saved right
 * away. (The web app's Gemini Live, wake word, background agents, coding agents and routines
 * don't run in a browser page: not here.)
 */

import { Play } from "lucide-react";
import { useEffect, useState } from "react";

import type { UserSettings } from "../../api/types";
import { messageOf } from "../../core/errors";
import { VOICE_RATES } from "../../identity/settings";
import { canSpeak, speak } from "../lib/speech";
import { chooseVoice, voiceChoices } from "../lib/voice/voice-choice";
import { useApp } from "./app-shell";
import { BriefPrefsPanel } from "./brief-prefs";
import { field, PageFrame } from "./page-frame";
import { Section } from "./settings-parts";
import { Button } from "./ui/button";

const SAMPLE = "Bom dia. Tens três reuniões hoje e duas tarefas para fechar.";

export function SettingsPage() {
  const { api } = useApp();
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api.getSettings().then(setSettings, (e) => setError(messageOf(e)));
  }, [api]);

  async function change(body: Partial<UserSettings>) {
    setError("");
    setSaved(false);
    try {
      const s = await api.patchSettings(body);
      setSettings(s);
      chooseVoice({ name: s.voice_name, rate: s.voice_rate });
      setSaved(true);
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <PageFrame title="Definições" actions={saved && <span className="text-xs text-muted-foreground">Guardado</span>}>
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      {settings && (
        <div className="space-y-10">
          <Section title="Voz">
            <VoiceChoice settings={settings} change={change} />
          </Section>
          <Section title="O meu dia">
            <BriefPrefsPanel onSaved={() => setSaved(true)} />
          </Section>
          <Section title="Ajuda">
            <CopyLastError />
          </Section>
        </div>
      )}
    </PageFrame>
  );
}

/** The browser's voices (Portuguese first), how fast, and a sample to hear the choice. */
function VoiceChoice({ settings, change }: { settings: UserSettings; change: (body: Partial<UserSettings>) => Promise<void> }) {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [rate, setRate] = useState(settings.voice_rate);

  useEffect(() => {
    if (!canSpeak()) return;
    const load = (): void => setVoices(voiceChoices(speechSynthesis.getVoices()));
    load();
    speechSynthesis.addEventListener("voiceschanged", load); // some browsers list them late
    return () => speechSynthesis.removeEventListener("voiceschanged", load);
  }, []);

  if (!canSpeak()) return <p className="text-xs text-muted-foreground">Este browser não tem voz. Usa o Edge ou o Chrome.</p>;
  return (
    <div className="space-y-4">
      <label className="block space-y-1.5">
        <span className="text-sm text-muted-foreground">A voz que lê as respostas</span>
        <select className={`${field} max-w-md`} value={settings.voice_name} onChange={(e) => void change({ voice_name: e.target.value })}>
          <option value="">A primeira em português de Portugal</option>
          {voices.map((v) => (
            <option key={v.name} value={v.name}>
              {v.name} · {v.lang}
            </option>
          ))}
        </select>
        <span className="block text-xs text-muted-foreground">
          As vozes são as do teu sistema e do teu browser: noutro PC, a lista pode ser outra.
        </span>
      </label>
      <label className="block space-y-1.5">
        <span className="text-sm text-muted-foreground">Velocidade: {rate.toFixed(1)}×</span>
        <input
          type="range"
          className="w-full max-w-md accent-[var(--brand)]"
          min={VOICE_RATES.min}
          max={VOICE_RATES.max}
          step={0.1}
          value={rate}
          onChange={(e) => setRate(Number(e.target.value))}
          onPointerUp={() => rate !== settings.voice_rate && void change({ voice_rate: rate })}
          onKeyUp={() => rate !== settings.voice_rate && void change({ voice_rate: rate })}
        />
      </label>
      <Button variant="outline" size="sm" onClick={() => speak(SAMPLE, () => undefined)}>
        <Play className="size-3.5" /> Ouvir um exemplo
      </Button>
    </div>
  );
}

/** The last error the user saw (masked: core/last-error.ts), to paste in a support request. */
function CopyLastError() {
  const { api } = useApp();
  const [state, setState] = useState<"" | "copied" | "none">("");
  const copy = async (): Promise<void> => {
    const text = api.lastError();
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
        {state === "copied" ? "Copiado: cola-o no pedido de ajuda." : state === "none" ? "Não houve erros." : "Sem chaves, emails nem números de conta."}
      </span>
    </div>
  );
}
