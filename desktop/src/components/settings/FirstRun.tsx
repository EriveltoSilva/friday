/**
 * The desktop app's first run: a few steps (why the camera and the microphone, the local
 * voice, getting to know you, the shortcuts), "Passo i de N", skippable. After that, once
 * per version, what is new (shared/whatsnew.json, the same list as the web).
 */

import { useState } from "react";
import whatsnew from "@shared/whatsnew.json";

const TOUR = "baio:desktop-tour";
const SEEN = "baio:whatsnew";
const LATEST = whatsnew[0];
const KIND: Record<string, string> = { new: "Novo", improved: "Melhor", fixed: "Corrigido" };

function initial(): "tour" | "news" | null {
  if (!localStorage.getItem(TOUR)) return "tour";
  return localStorage.getItem(SEEN) === LATEST.version ? null : "news";
}

export function FirstRun({ onSettings }: { onSettings: () => void }) {
  const [show, setShow] = useState(initial);
  const [i, setI] = useState(0);
  const close = () => {
    localStorage.setItem(TOUR, "done");
    localStorage.setItem(SEEN, LATEST.version);
    setShow(null);
  };

  if (show === "news")
    return (
      <div className="settings" role="dialog" aria-label="Novidades">
        <header>
          <h2>Novidades {LATEST.version}</h2>
          <button type="button" onClick={close} aria-label="Fechar">
            ✕
          </button>
        </header>
        {LATEST.items.map((item) => (
          <section key={item.title}>
            <h3>
              {KIND[item.kind] ?? item.kind} · {item.title}
            </h3>
            <p className="muted">{item.text}</p>
          </section>
        ))}
      </div>
    );
  if (show !== "tour") return null;

  const steps: [string, React.ReactNode][] = [
    [
      "Câmara e microfone",
      "A câmara segue as tuas mãos no palco (nada é gravado nem enviado) e o microfone serve para falares comigo. O Windows pode perguntar: diz que sim.",
    ],
    [
      "Voz local",
      <>
        Para falar comigo sem rede, e para a palavra de ativação, transfere a voz local (~750 MB, uma vez).{" "}
        <button type="button" className="link" onClick={onSettings}>
          Abrir Definições
        </button>
      </>,
    ],
    [
      "Sobre ti",
      "Na app web faço-te quatro perguntas para te conhecer. Também podes simplesmente falar comigo: o que me contares fica em «O que o BAIO sabe sobre mim».",
    ],
    [
      "Atalhos",
      <ul>
        <li>V ou o orb Voz: falar comigo</li>
        <li>Ctrl+Alt (em qualquer lado): segura para falar, toca para mãos livres</li>
        <li>«olá BAIO»: liga em Definições (tecla ,)</li>
        <li>O ícone na bandeja abre o BAIO e as Definições</li>
      </ul>,
    ],
  ];
  const [title, body] = steps[i];
  const last = i === steps.length - 1;
  return (
    <div className="settings" role="dialog" aria-label={title}>
      <header>
        <h2>{title}</h2>
        <button type="button" onClick={close} aria-label="Saltar">
          ✕
        </button>
      </header>
      <section className="muted">{body}</section>
      <div className="row">
        <span className="muted">
          Passo {i + 1} de {steps.length}
        </span>
        <span style={{ flex: 1 }} />
        {i > 0 && (
          <button type="button" onClick={() => setI(i - 1)}>
            Anterior
          </button>
        )}
        <button type="button" onClick={() => (last ? close() : setI(i + 1))}>
          {last ? "Começar" : "Seguinte"}
        </button>
      </div>
    </div>
  );
}
