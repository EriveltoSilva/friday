"use client";

/**
 * The hand-tracked stage: the page skeleton plus the boot screen and
 * toasts. All per-frame work happens in StageEngine (lib/stage/engine.ts);
 * this component only mounts it and shows what it reports.
 */

import { useEffect, useRef, useState } from "react";
import { type BootStatus, StageEngine } from "@/lib/stage/engine";
import type { LiveStatus } from "@/lib/stage/live";
import "./stage.css";

const HINT =
  "toca no ANEL = orbs · orb FICHEIROS = explorador · TOCA = abrir/botão · pinça e arrasta na lista = scroll " +
  "(solta a meio = inércia) · pinça na barra = mover · MÃO ABERTA a varrer → = voltar, ← = avançar, ↑↓ = página · " +
  "duas mãos = escalar · segura ~1s = rodar 3D · PALMAS = anel ao centro · ✌ parado = repor tudo · ESPREMER um cartão = resumo falado · " +
  "duas mãos abertas paradas ~1s = MODO COMPUTADOR (a mão vira o rato do Windows) · " +
  "V ou orb VOZ = conversar com o assistente · rato também funciona · V voz / Z resumir / S som de pensar / M modo computador / F ficheiros / ⌫ voltar / PgUp PgDn / R / C câmara / D debug";

interface Toast {
  id: number;
  message: string;
  ms: number;
}

export default function Stage() {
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
      onToast: (message, ms = 2500) => setToast({ id: Date.now(), message, ms }),
    });
    void engine.start();
    return () => engine.stop();
  }, []);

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
        </div>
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
