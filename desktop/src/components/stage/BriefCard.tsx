/**
 * The day's brief on the stage while the voice tells it (daily_brief, or the PC opened
 * for the first time today): the sections and their points, the morning's or the end of
 * the day's. Closes with its X, Escape, or when the assistant clears the screen.
 */

import { useEffect, useState } from "react";
import { API_BASE } from "@/lib/stage/api";

interface Item {
  id: string;
  title: string;
  when: string;
  detail: string;
  important: boolean;
}
interface Section {
  key: string;
  title: string;
  items: Item[];
  error: string;
}

export function BriefCard({ kind, onClose }: { kind: "day" | "evening"; onClose: () => void }) {
  const [sections, setSections] = useState<Section[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch(`${API_BASE}/me/brief${kind === "evening" ? "/evening" : ""}`, { cache: "no-store" })
      .then(async (res) => (res.ok ? setSections(((await res.json()) as { sections: Section[] }).sections) : setError(`HTTP ${res.status}`)))
      .catch(() => setError("o servidor não respondeu"));
  }, [kind]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside className="stage-brief" aria-label={kind === "evening" ? "Fecho do dia" : "O meu dia"}>
      <div className="viewer-bar">
        <span>{kind === "evening" ? "FECHO DO DIA" : "O MEU DIA"}</span>
        <button type="button" onClick={onClose} aria-label="Fechar">
          ✕
        </button>
      </div>
      {error && <p className="viewer-note">não consegui ler o resumo ({error})</p>}
      {!sections && !error && <p className="viewer-note">a preparar o teu dia…</p>}
      {sections?.length === 0 && <p className="viewer-note">hoje não há nada à tua espera</p>}
      {sections?.map((s) => (
        <section key={s.key}>
          <h4>{s.title}</h4>
          <ul>
            {s.items.map((i) => (
              <li key={i.id} className={i.important ? "important" : ""}>
                {i.when && <time>{i.when}</time>}
                <span>{i.title}</span>
              </li>
            ))}
          </ul>
          {s.error && <small>{s.error}</small>}
        </section>
      ))}
    </aside>
  );
}
