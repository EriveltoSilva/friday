
/**
 * The hand-tracked stage: the page skeleton plus the boot screen and
 * toasts. All per-frame work happens in StageEngine (lib/stage/engine.ts);
 * this component only mounts it and shows what it reports.
 */

import { useEffect, useRef, useState } from "react";
import { AgentsDock } from "@/components/agents/AgentsDock";
import { FirstRun } from "@/components/settings/FirstRun";
import { Settings } from "@/components/settings/Settings";
import { type BootStatus, StageEngine } from "@/lib/stage/engine";
import type { LiveStatus } from "@/lib/stage/live";
import type { Approval, Shown } from "@/lib/stage/talk";
import { watchNotices } from "@/lib/stage/notices";
import { BriefCard } from "./BriefCard";
import { PageViewer } from "./PageViewer";
import "./stage.css";

const HINT =
  "toca no ANEL = orbs · orb FICHEIROS = explorador · TOCA = abrir/botão · pinça e arrasta na lista = scroll " +
  "(solta a meio = inércia) · pinça na barra = mover · MÃO ABERTA a varrer → = voltar, ← = avançar, ↑↓ = página · " +
  "duas mãos = escalar · segura ~1s = rodar 3D · PALMAS = anel ao centro · ✌ parado = repor tudo · ESPREMER um cartão = resumo falado · " +
  "duas mãos abertas paradas ~1s = MODO COMPUTADOR (a mão vira o rato do Windows) · 🤘 parado = vista normal · " +
  "V ou orb VOZ = conversar com o assistente · rato também funciona · V voz / Z resumir / S som de pensar / M modo computador / F ficheiros / ⌫ voltar / PgUp PgDn / R / C câmara / D debug / , definições";

interface StageProps {
  away: boolean; // the web view is in front: only 🤘 counts (no keys, mouse or other gestures)
  onRock: () => void; // 🤘 held: switch between the web view and the stage
  onLeave: () => void; // the button back to the web view
}

interface Toast {
  id: number;
  message: string;
  ms: number;
}

export default function Stage({ away, onRock, onLeave }: StageProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const layerRef = useRef<HTMLDivElement>(null);
  const cursorLayerRef = useRef<HTMLDivElement>(null);
  const debugRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<BootStatus>({ phase: "loading" });
  const [toast, setToast] = useState<Toast | null>(null);
  const [slowBoot, setSlowBoot] = useState(false);
  const [desktopMode, setDesktopMode] = useState(false);
  const [voice, setVoice] = useState<LiveStatus>("off");
  const [captions, setCaptions] = useState({ user: "", assistant: "" });
  const [wake, setWake] = useState(false); // the wake phrase is being listened for
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [engine, setEngine] = useState<StageEngine | null>(null);
  const [approval, setApproval] = useState<Approval | null>(null); // an action waiting for a yes
  const [shownFile, setShownFile] = useState<Shown | null>(null); // open_file: a file on the server
  const [brief, setBrief] = useState<"day" | "evening" | null>(null); // the brief's card while told
  const [answer, setAnswer] = useState<{ id: string; rating: number } | null>(null); // 👍/👎
  const awayRef = useRef(away);
  const rockRef = useRef(onRock);

  useEffect(() => {
    const engine = new StageEngine({
      video: videoRef.current!,
      layer: layerRef.current!,
      cursorLayer: cursorLayerRef.current!,
      debug: debugRef.current!,
      onStatus: setStatus,
      onDesktopMode: setDesktopMode,
      onVoice: (s) => {
        setVoice(s);
        if (s === "off") setCaptions({ user: "", assistant: "" });
      },
      onCaption: (who, text) => setCaptions((c) => ({ ...c, [who]: text })),
      onWake: setWake,
      onApproval: setApproval,
      onShow: setShownFile,
      onBrief: setBrief,
      onAnswer: (id) => setAnswer(id ? { id, rating: 0 } : null),
      onRock: () => rockRef.current(),
      onToast: (message, ms = 2500) => setToast({ id: Date.now(), message, ms }),
    });
    engine.setAway(awayRef.current);
    void engine.start();
    setEngine(engine);
    // the day's alerts: a toast, and the voice says it at a calm moment
    const offNotices = watchNotices((n) => {
      setToast({ id: Date.now(), message: n.body ? `${n.title} · ${n.body}` : n.title, ms: 6000 });
      engine.talk.note(`Aviso para o utilizador, diz-lho numa frase: ${n.title}. ${n.body}`.trim());
    });
    // opening the app counts as the day starting, like unlocking the PC
    void engine.talk.dayStarts();
    // Definições: from the tray menu, or the "," key
    const offTray = (window as { jarvis?: { talk?: { onOpenSettings(fn: () => void): () => void } } }).jarvis?.talk?.onOpenSettings(() =>
      setSettingsOpen(true),
    );
    const onKey = (e: KeyboardEvent) => !awayRef.current && e.key === "," && setSettingsOpen(true);
    window.addEventListener("keydown", onKey);
    return () => {
      engine.stop();
      offNotices();
      offTray?.();
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  useEffect(() => {
    rockRef.current = onRock;
  }, [onRock]);

  useEffect(() => {
    awayRef.current = away;
    engine?.setAway(away);
  }, [away, engine]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), toast.ms);
    return () => window.clearTimeout(timer);
  }, [toast]);

  // The first run downloads the hand model; say so if it takes a while.
  useEffect(() => {
    if (status.phase !== "loading") return;
    const timer = window.setTimeout(() => setSlowBoot(true), 12000);
    return () => window.clearTimeout(timer);
  }, [status.phase]);

  return (
    <div className={desktopMode ? "stage desktop-mode" : "stage"}>
      <video ref={videoRef} className="stage-camera" autoPlay playsInline muted />
      <div ref={layerRef} className="stage-layer" />
      <div ref={cursorLayerRef} className="stage-cursors" />

      {status.phase !== "ready" && (
        <div className="stage-boot" role="status">
          {status.phase === "loading" ? (
            <>
              <span>ASSISTANT</span>
              <small>a carregar o detetor de mãos… permite o acesso à câmara</small>
              {slowBoot && (
                <small className="muted">
                  ainda a carregar? o detetor de mãos (~26 MB, servido localmente) pode demorar na primeira vez; confirma que a câmara foi permitida.
                </small>
              )}
            </>
          ) : (
            <>
              <span>O PALCO NÃO ARRANCOU</span>
              <small className="error">{status.message}</small>
            </>
          )}
        </div>
      )}

      {desktopMode && (
        <div className="stage-desktop" role="status">
          <span>MODO COMPUTADOR</span>
          <ul>
            <li>palma = mover o rato</li>
            <li>pinça polegar + indicador = clique (segurar = arrastar)</li>
            <li>pinça polegar + médio = clique direito</li>
            <li>punho a subir / descer = scroll</li>
            <li>punho sacudido → / ← = voltar / avançar</li>
            <li>✌ parado = teclado no ecrã</li>
          </ul>
          <small>duas mãos abertas paradas ~1s (ou tecla M) = voltar ao palco</small>
        </div>
      )}

      {voice !== "off" && (
        <div className="stage-captions" role="log" aria-live="polite">
          <span className={`voice-dot ${voice}`}>{voice === "connecting" ? "a ligar…" : "voz"}</span>
          {captions.user && <p className="you">{captions.user}</p>}
          {captions.assistant && <p className="assistant">{captions.assistant}</p>}
          {answer && engine && (
            <div className="stage-rating" aria-label="Avaliar a resposta">
              {([1, -1] as const).map((r) => (
                <button
                  key={r}
                  type="button"
                  className={answer.rating === r ? "on" : ""}
                  title={r === 1 ? "Boa resposta" : "Má resposta"}
                  aria-pressed={answer.rating === r}
                  onClick={() => {
                    const next = answer.rating === r ? 0 : r;
                    setAnswer({ ...answer, rating: next });
                    engine.talk.rate(next).catch(() => setAnswer((a) => (a ? { ...a, rating: answer.rating } : a)));
                  }}
                >
                  {r === 1 ? "👍" : "👎"}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {brief && <BriefCard kind={brief} onClose={() => setBrief(null)} />}
      {shownFile && <PageViewer file={shownFile} onClose={() => setShownFile(null)} />}

      {approval && engine && (
        <div className="stage-approval" role="alertdialog" aria-label="Aprovar a ação">
          <div className="approval-orb">
            <small>precisa do teu sim</small>
            <p>{approval.what || "uma ação espera pela tua aprovação"}</p>
            <div className="approval-buttons">
              <button type="button" className="approve" onClick={() => void engine.talk.answer(true)}>
                Aprovo
              </button>
              <button type="button" className="deny" onClick={() => void engine.talk.answer(false)}>
                Nego
              </button>
            </div>
            <small className="muted">ou diz «eu aprovo» / «eu nego»</small>
          </div>
        </div>
      )}

      {wake && voice === "off" && (
        <div className="wake-dot" role="status" title="A ouvir a palavra de ativação (desliga em Definições)">
          a ouvir «olá {engine?.talk.settings?.wake_name ?? "BAIO"}»
        </div>
      )}
      <button type="button" className="stage-leave" onClick={onLeave} title="Voltar à vista normal (ou 🤘)">
        ← Jarvis
      </button>
      <button type="button" className="settings-open" onClick={() => setSettingsOpen(true)} aria-label="Definições">
        ⚙
      </button>
      {settingsOpen && engine && <Settings talk={engine.talk} onClose={() => setSettingsOpen(false)} />}
      {!settingsOpen && status.phase === "ready" && <FirstRun onSettings={() => setSettingsOpen(true)} />}

      {status.phase === "ready" && (
        <AgentsDock
          onToast={(message) => setToast({ id: Date.now(), message, ms: 4000 })}
          onNote={(text) => engine?.talk.note(text)}
        />
      )}
      <p className="stage-hint">{HINT}</p>
      <div ref={debugRef} className="stage-debug" hidden />
      {toast && (
        <div key={toast.id} className="stage-toast" role="status">
          {toast.message}
        </div>
      )}
    </div>
  );
}
