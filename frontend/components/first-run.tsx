"use client";

/**
 * The first time someone opens the BAIO: a few steps (what it does, the microphone and
 * why, the voice, getting to know them, shortcuts), "Passo i de N", skippable. After
 * that, once per version, what is new (lib/common/whatsnew.json). Mounted by the app shell.
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { api, type Chat, patch, post, type UserSettings } from "@/lib/api";
import whatsnew from "@/lib/common/whatsnew.json";

const SEEN = "baio:whatsnew";
const LATEST = whatsnew[0];
const KIND = { new: "Novo", improved: "Melhor", fixed: "Corrigido" } as Record<string, string>;

export function FirstRun() {
  const [show, setShow] = useState<"tour" | "news" | null>(null);

  useEffect(() => {
    api<UserSettings>("/me/settings").then(
      (s) => {
        if (!s.tour_done) setShow("tour");
        else if (localStorage.getItem(SEEN) !== LATEST.version) setShow("news");
      },
      () => {},
    );
  }, []);

  const close = () => {
    localStorage.setItem(SEEN, LATEST.version); // a new user's news are the tour
    setShow(null);
  };
  if (show === "tour") return <Tour onDone={close} />;
  if (show === "news") return <WhatsNew onClose={close} />;
  return null;
}

function WhatsNew({ onClose }: { onClose: () => void }) {
  return (
    <Modal title={`Novidades da versão ${LATEST.version}`} onClose={onClose}>
      <ul className="space-y-3">
        {LATEST.items.map((item) => (
          <li key={item.title}>
            <p className="text-sm font-medium">
              <span className="mr-2 rounded bg-brand/10 px-1.5 py-0.5 text-xs text-brand">{KIND[item.kind] ?? item.kind}</span>
              {item.title}
            </p>
            <p className="mt-0.5 text-sm text-muted-foreground">{item.text}</p>
          </li>
        ))}
      </ul>
      <div className="mt-5 flex justify-end">
        <Button onClick={onClose}>Fechar</Button>
      </div>
    </Modal>
  );
}

function Tour({ onDone }: { onDone: () => void }) {
  const router = useRouter();
  const [i, setI] = useState(0);
  const [mic, setMic] = useState<"" | "ok" | "no">("");
  const [mode, setMode] = useState<UserSettings["voice_mode"]>("auto");

  const finish = async (then?: () => Promise<void>) => {
    await patch("/me/settings", { tour_done: true }).catch(() => {});
    onDone();
    await then?.();
  };
  const askMic = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
      setMic("ok");
    } catch {
      setMic("no");
    }
  };
  const chooseMode = (m: UserSettings["voice_mode"]) => {
    setMode(m);
    void patch("/me/settings", { voice_mode: m }).catch(() => {});
  };

  const steps: { title: string; body: React.ReactNode }[] = [
    {
      title: "Olá, sou o BAIO",
      body: (
        <p>
          Respondo por escrito ou por voz, uso ferramentas por ti (com a tua confirmação para o que não se desfaz),
          lembro-me do que me contas e aprendo procedimentos que tu aprovas.
        </p>
      ),
    },
    {
      title: "O microfone",
      body: (
        <>
          <p>Para falares comigo, o browser tem de me deixar ouvir. Só oiço quando carregas no microfone.</p>
          <div className="mt-3 flex items-center gap-3">
            <Button variant="outline" onClick={() => void askMic()}>
              Permitir o microfone
            </Button>
            {mic === "ok" && <span className="text-sm text-brand">Pronto, já te oiço.</span>}
            {mic === "no" && <span className="text-sm text-destructive">O browser não deixou: vê o cadeado na barra de endereço.</span>}
          </div>
        </>
      ),
    },
    {
      title: "A voz",
      body: (
        <>
          <p>Como preferes que fale contigo? Podes mudar em Definições.</p>
          <div className="mt-3 space-y-2">
            {(
              [
                ["auto", "Automático: o Gemini Live, e a voz clássica se ele falhar"],
                ["live", "Gemini Live: a mais natural"],
                ["classic", "Clássica: sem Google (na app de desktop funciona mesmo sem rede, com a voz local)"],
              ] as const
            ).map(([m, label]) => (
              <label key={m} className="flex cursor-pointer items-center gap-2 text-sm">
                <input type="radio" checked={mode === m} onChange={() => chooseMode(m)} />
                {label}
              </label>
            ))}
          </div>
        </>
      ),
    },
    {
      title: "Sobre ti",
      body: (
        <>
          <p>
            Quatro perguntas rápidas e começo a conhecer-te: em que trabalhas e como gostas que te responda. Vês e apagas o
            que sei em «O que o BAIO sabe sobre mim».
          </p>
          <Button
            className="mt-3"
            onClick={() => void finish(async () => router.push(`/chat/${(await post<Chat>("/chats/intro", {})).id}`))}
          >
            Começar a conversa
          </Button>
        </>
      ),
    },
    {
      title: "Atalhos",
      body: (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          <li>Enter envia; Shift+Enter muda de linha.</li>
          <li>O microfone ao lado da caixa começa e acaba a conversa de voz.</li>
          <li>Na app de desktop: segura Ctrl+Alt para falar, ou diz «olá BAIO» (liga em Definições).</li>
          <li>Definições, procedimentos e memória estão no menu com o teu nome.</li>
        </ul>
      ),
    },
  ];
  const step = steps[i];
  const last = i === steps.length - 1;
  return (
    <Modal title={step.title} onClose={() => void finish()}>
      <div className="text-sm leading-relaxed">{step.body}</div>
      <div className="mt-6 flex items-center justify-between">
        <span className="text-xs text-muted-foreground">
          Passo {i + 1} de {steps.length}
        </span>
        <div className="flex gap-2">
          {!last && (
            <Button variant="ghost" onClick={() => void finish()}>
              Saltar
            </Button>
          )}
          {i > 0 && (
            <Button variant="outline" onClick={() => setI(i - 1)}>
              Anterior
            </Button>
          )}
          <Button onClick={() => (last ? void finish() : setI(i + 1))}>{last ? "Começar" : "Seguinte"}</Button>
        </div>
      </div>
    </Modal>
  );
}
