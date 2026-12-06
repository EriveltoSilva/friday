/**
 * "Modelo local" in Definições (desktop only, never on the web): the Ollama of this PC and
 * its models. Choosing one makes the desktop's conversations run on it: the server asks this
 * PC (paired, like the pc_* tools), Ollama answers on 127.0.0.1, and nothing goes to a cloud
 * model, not even when it fails. It uses the classic voice (Live is Google's).
 */

import { useCallback, useEffect, useState } from "react";
import type { OllamaInfo } from "@/lib/stage/api";
import type { UserSettings } from "@/lib/stage/talk";

const GB = 1024 ** 3;
const SUGGESTED = "qwen3:8b";

export function LocalModelSection({ chosen, save }: { chosen: string; save: (p: Partial<UserSettings>) => Promise<void> }) {
  const device = window.jarvis?.device;
  const [info, setInfo] = useState<OllamaInfo | null>(null);

  const look = useCallback(async () => {
    if (device) setInfo(await device.ollama().catch(() => null));
  }, [device]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- looked at once when Definições opens
    void look();
  }, [look]);

  if (!device) return null;
  return (
    <section>
      <h3>Modelo local</h3>
      <p className="muted">
        Um modelo que corre neste PC, no Ollama: a conversa não vai para nenhum modelo na nuvem. Precisa do PC ligado
        ao BAIO (em «Este PC»). Usa a voz clássica.
      </p>
      {!info?.running && (
        <p className="muted">
          {info?.installed
            ? "O Ollama está instalado mas não está a correr: abre-o e carrega em «Ver outra vez»."
            : "O Ollama não está instalado. Instala-o a partir de ollama.com e volta aqui."}
        </p>
      )}
      {info?.running && info.models.length === 0 && (
        <p className="muted">
          O Ollama não tem modelos. Num terminal: <code>ollama pull {SUGGESTED}</code>
        </p>
      )}
      <label className="choice">
        <input type="radio" name="local-model" checked={!chosen} onChange={() => void save({ local_model: "" })} />
        <span>Os modelos do servidor</span>
      </label>
      {info?.models.map((m) => (
        <label className="choice" key={m.name}>
          <input
            type="radio"
            name="local-model"
            checked={chosen === m.name}
            onChange={() => void save({ local_model: m.name, voice_mode: "classic" })}
          />
          <span>
            {m.name} <small>{[m.family, m.size ? `${(m.size / GB).toFixed(1)} GB` : ""].filter(Boolean).join(" · ")}</small>
          </span>
        </label>
      ))}
      {chosen && !info?.models.some((m) => m.name === chosen) && (
        <p className="muted">O modelo escolhido ({chosen}) não está neste Ollama agora: as respostas vão falhar.</p>
      )}
      <div className="row">
        <button type="button" onClick={() => void look()}>
          Ver outra vez
        </button>
      </div>
    </section>
  );
}
