/**
 * "Memória" in Definições, the same as the web page (/memoria) in short: what the BAIO knows
 * about me. A fact learned after reading an email, a page or a connected app waits for review
 * ("por rever"): it is not used until I trust it. Writing and correcting facts is on the web.
 */

import { useCallback, useEffect, useState } from "react";
import { call } from "./AgentSection";

interface Memory {
  id: string;
  content: string;
  pinned: boolean;
  trust: "trusted" | "auto" | "untrusted";
}

export function MemorySection() {
  const [facts, setFacts] = useState<Memory[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const all = await call<Memory[]>("/me/memories").catch(() => []);
    setFacts(all.slice().sort((a, b) => Number(b.trust === "untrusted") - Number(a.trust === "untrusted")));
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loaded once when Definições opens
    void load();
  }, [load]);

  const act = (p: Promise<unknown>) =>
    p.then(load, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  const review = facts.filter((m) => m.trust === "untrusted").length;

  return (
    <section>
      <h3>Memória</h3>
      <p className="muted">
        O que o BAIO sabe sobre ti. {review > 0 ? `${review} por rever: ` : ""}o que aprendeu depois de ler um email,
        uma página ou uma app ligada só é usado quando confiares. Escrever e corrigir faz-se na web, em Memória.
      </p>
      {facts.length === 0 && <p className="muted">Ainda não sei nada sobre ti.</p>}
      {facts.slice(0, 30).map((m) => (
        <div className="row" key={m.id}>
          <span>
            {m.content} {m.trust === "untrusted" && <small>por rever</small>}
            {m.pinned && <small> · fixado</small>}
          </span>
          {m.trust === "untrusted" && (
            <button type="button" onClick={() => void act(call(`/me/memories/${m.id}`, "PATCH", { trust: "trusted" }))}>
              Confiar
            </button>
          )}
          <button type="button" onClick={() => void act(call(`/me/memories/${m.id}`, "DELETE"))}>
            Esquecer
          </button>
        </div>
      ))}
      {error && <p className="muted">{error}</p>}
    </section>
  );
}
