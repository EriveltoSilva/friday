/**
 * Definições, in the desktop app (the web has its own page): the voice mode, the local
 * voice (download the offline models), the wake phrase and the talk shortcut. Saved in
 * the user's settings on the server (PATCH /me/settings), then applied by Talk.
 * Opened from the tray menu, the gear button or the "," key.
 */

import { useCallback, useEffect, useState } from "react";
import { lastError } from "@/lib/common/errors.ts";
import { cleanWakeName } from "@/lib/common/voice/wake.ts";
import { AdminSection } from "./AdminSection";
import { AgentSection } from "./AgentSection";
import { DeviceSection } from "./DeviceSection";
import { LocalModelSection } from "./LocalModelSection";
import { MemorySection } from "./MemorySection";
import { type Talk, type UserSettings, loadSettings, loadVoices, saveSettings } from "@/lib/stage/talk";

const MODES: [UserSettings["voice_mode"], string, string][] = [
  ["auto", "Automático", "Gemini Live; se falhar, proponho a voz clássica"],
  ["live", "Gemini Live", "a voz mais natural (precisa da Google)"],
  ["classic", "Clássica", "sem Google: o servidor, ou este PC sem rede"],
];
const SHORTCUT = /^[a-z]+(\+[a-z0-9]+){0,3}$/;

interface Local {
  ready: boolean;
  bytes: number;
  have: number;
  downloading: boolean;
}

const mb = (n: number) => `${Math.round(n / 1e6)} MB`;

export function Settings({ talk, onClose }: { talk: Talk; onClose: () => void }) {
  const [s, setS] = useState<UserSettings | null>(talk.settings);
  const [local, setLocal] = useState<Local | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [name, setName] = useState(talk.settings?.wake_name ?? "BAIO");
  const [shortcut, setShortcut] = useState(talk.settings?.talk_shortcut ?? "ctrl+alt");
  const [error, setError] = useState("");
  const [voices, setVoices] = useState<Awaited<ReturnType<typeof loadVoices>>>([]);
  const voice = window.jarvis?.voice;

  useEffect(() => void loadVoices().then(setVoices), []);

  const refreshLocal = useCallback(async () => setLocal((await voice?.status().catch(() => null)) ?? null), [voice]);

  useEffect(() => {
    if (talk.settings) return;
    void loadSettings().then((loaded) => {
      if (!loaded) return setError("Não consegui ler as definições.");
      setS(loaded);
      setName(loaded.wake_name);
      setShortcut(loaded.talk_shortcut);
    });
  }, [talk]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading the models' status from the app
    void refreshLocal();
    return voice?.onProgress(setProgress);
  }, [voice, refreshLocal]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const [copied, setCopied] = useState("");
  async function copyError() {
    const text = lastError("BAIO desktop");
    if (text) await navigator.clipboard.writeText(text);
    setCopied(text ? "copiado: cola-o no pedido de ajuda" : "não houve erros");
  }

  async function save(patch: Partial<UserSettings>) {
    setError("");
    try {
      const saved = await saveSettings(patch);
      setS(saved);
      await talk.apply(saved);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function download() {
    if (!voice) return;
    setError("");
    setLocal((l) => l && { ...l, downloading: true });
    const r = await voice.download();
    if (r.error) setError(r.code === "disk" ? r.error : `A transferência falhou: ${r.error}`);
    setProgress(null);
    await refreshLocal();
    await talk.apply();
  }

  function saveName() {
    const clean = cleanWakeName(name);
    if ("why" in clean) return setError(clean.why);
    setName(clean.name);
    void save({ wake_name: clean.name });
  }

  function saveShortcut() {
    const keys = shortcut.toLowerCase().replace(/\s+/g, "");
    if (!SHORTCUT.test(keys)) return setError("O atalho é como ctrl+alt ou ctrl+shift+b.");
    setShortcut(keys);
    void save({ talk_shortcut: keys });
  }

  if (!s) return error ? <div className="settings settings-error">{error}</div> : null;
  return (
    <div className="settings" role="dialog" aria-label="Definições">
      <header>
        <h2>Definições</h2>
        <button type="button" onClick={onClose} aria-label="Fechar">
          ✕
        </button>
      </header>

      <section>
        <h3>Modo de voz</h3>
        {MODES.map(([mode, label, hint]) => (
          <label key={mode} className="choice">
            <input type="radio" name="voice_mode" checked={s.voice_mode === mode} onChange={() => void save({ voice_mode: mode })} />
            <span>
              {label} <small>{hint}</small>
            </span>
          </label>
        ))}
        {voices.length > 0 && (
          <label className="choice">
            <span>
              Voz do Gemini Live <small>na próxima conversa por voz</small>
            </span>
            <select value={s.voice_name ?? ""} onChange={(e) => void save({ voice_name: e.target.value })}>
              <option value="">A do servidor</option>
              {voices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.id} · {v.style}
                  {v.jarvis ? " · a voz do Jarvis do Eric" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
      </section>

      <section>
        <h3>Voz local (sem rede)</h3>
        {!voice ? (
          <p className="muted">Só na app de desktop.</p>
        ) : local?.ready ? (
          <p className="muted">Transferida ({mb(local.bytes)}): a voz clássica funciona mesmo sem servidor.</p>
        ) : local?.downloading || progress ? (
          <>
            <progress value={progress?.done ?? 0} max={progress?.total ?? local?.bytes ?? 1} />
            <p className="muted">
              {progress ? `${mb(progress.done)} de ${mb(progress.total)}` : "a começar…"}{" "}
              <button type="button" className="link" onClick={() => void voice.cancel()}>
                parar
              </button>
            </p>
          </>
        ) : (
          <>
            <p className="muted">
              Reconhecimento de fala (Parakeet), deteção de voz (Silero) e a voz portuguesa (Piper):{" "}
              {local ? mb(local.bytes) : "…"}, transferidos uma vez e verificados.
            </p>
            <button type="button" onClick={() => void download()}>
              {local?.have ? "Continuar a transferência" : "Transferir"}
            </button>
          </>
        )}
      </section>

      <section>
        <h3>Palavra de ativação</h3>
        <label className="choice">
          <input
            type="checkbox"
            checked={s.wake_word}
            disabled={!local?.ready && !s.wake_word}
            onChange={(e) => void save({ wake_word: e.target.checked })}
          />
          <span>
            Ouvir «olá {s.wake_name}» <small>{local?.ready ? "tudo neste PC; nada é enviado" : "precisa da voz local"}</small>
          </span>
        </label>
        <div className="row">
          <input value={name} onChange={(e) => setName(e.target.value)} aria-label="Nome" maxLength={20} />
          <button type="button" onClick={saveName} disabled={name === s.wake_name}>
            Guardar nome
          </button>
        </div>
      </section>

      <section>
        <h3>Atalho para falar</h3>
        <p className="muted">Segura para falar; um toque liga as mãos livres (outro toque desliga).</p>
        <div className="row">
          <input value={shortcut} onChange={(e) => setShortcut(e.target.value)} aria-label="Atalho" />
          <button type="button" onClick={saveShortcut} disabled={shortcut === s.talk_shortcut}>
            Guardar atalho
          </button>
        </div>
      </section>

      {s.brief && (
        <section>
          <h3>O meu dia</h3>
          <label className="choice">
            <input type="checkbox" checked={s.brief.on_unlock} onChange={(e) => void save({ brief: { ...s.brief!, on_unlock: e.target.checked } })} />
            <span>
              Contar-mo ao abrir o PC <small>na primeira vez do dia que abres ou desbloqueias o PC</small>
            </span>
          </label>
          <label className="choice">
            <input type="checkbox" checked={s.brief.enabled} onChange={(e) => void save({ brief: { ...s.brief!, enabled: e.target.checked } })} />
            <span>Preparar o resumo todos os dias às</span>
            <input type="time" value={s.brief.at} aria-label="Hora do resumo" onChange={(e) => e.target.value && void save({ brief: { ...s.brief!, at: e.target.value } })} />
          </label>
          <label className="choice">
            <input type="checkbox" checked={s.brief.evening} onChange={(e) => void save({ brief: { ...s.brief!, evening: e.target.checked } })} />
            <span>Fecho do dia às</span>
            <input
              type="time"
              value={s.brief.evening_at}
              aria-label="Hora do fecho do dia"
              onChange={(e) => e.target.value && void save({ brief: { ...s.brief!, evening_at: e.target.value } })}
            />
          </label>
          <label className="choice">
            <input type="checkbox" checked={s.brief.alerts} onChange={(e) => void save({ brief: { ...s.brief!, alerts: e.target.checked } })} />
            <span>
              Avisos durante o dia <small>reuniões, emails importantes, agentes que terminam</small>
            </span>
          </label>
          <div className="row">
            <span className="muted">Não incomodar das</span>
            <input type="time" value={s.brief.quiet_from} aria-label="Não incomodar desde" onChange={(e) => e.target.value && void save({ brief: { ...s.brief!, quiet_from: e.target.value } })} />
            <span className="muted">às</span>
            <input type="time" value={s.brief.quiet_to} aria-label="Não incomodar até" onChange={(e) => e.target.value && void save({ brief: { ...s.brief!, quiet_to: e.target.value } })} />
          </div>
          <p className="muted">As secções, a cidade e os interesses mudam-se na web, em Definições → O meu dia.</p>
        </section>
      )}

      <AgentSection off={s.skills_off ?? []} save={save} />

      <MemorySection />

      <DeviceSection folders={s.pc_folders ?? []} save={save} />

      <LocalModelSection chosen={s.local_model ?? ""} save={save} />

      <AdminSection />

      <section>
        <h3>Ajuda</h3>
        <div className="row">
          <button type="button" onClick={() => void copyError()}>
            Copiar último erro
          </button>
          <span className="muted">{copied || "sem chaves, emails nem números de conta"}</span>
        </div>
      </section>

      {error && <p className="settings-error">{error}</p>}
    </div>
  );
}
