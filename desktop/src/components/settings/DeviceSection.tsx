/**
 * "Este PC" in Definições: pair this PC with the BAIO (so the agent can see and work its
 * windows, electron/device), unpair it, and the folders where it may handle files.
 */

import { useCallback, useEffect, useState } from "react";
import type { DesktopDevice } from "@/lib/stage/api";
import type { UserSettings } from "@/lib/stage/talk";

type Status = Awaited<ReturnType<DesktopDevice["status"]>>;

const SAID: Record<Status["status"], string> = {
  on: "ligado: o BAIO pode ver e usar as janelas deste PC",
  connecting: "a ligar…",
  off: "desligado do servidor (volto a tentar sozinho)",
  unpaired: "foi desemparelhado: emparelha de novo",
};

export function DeviceSection({ folders, save }: { folders: string[]; save: (p: Partial<UserSettings>) => Promise<void> }) {
  const device = window.jarvis?.device;
  const [st, setSt] = useState<Status | null>(null);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => setSt((await device?.status().catch(() => null)) ?? null), [device]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the app's state, read now and every few seconds
    void refresh();
    const t = window.setInterval(() => void refresh(), 3000);
    return () => window.clearInterval(t);
  }, [refresh]);

  if (!device) return null;

  async function pair() {
    setError("");
    const r = await device!.pair();
    if (r.error) setError(r.error);
    await refresh();
  }

  async function addFolder() {
    const chosen = await device!.chooseFolder();
    if (chosen && !folders.includes(chosen)) await save({ pc_folders: [...folders, chosen].slice(0, 10) });
  }

  return (
    <section>
      <h3>Este PC</h3>
      {!st?.windows && <p className="muted">Usar as janelas só funciona no Windows.</p>}
      {st?.paired ? (
        <div className="row">
          <span className="muted">
            {st.name}: {SAID[st.status]}
          </span>
          <button type="button" className="link" onClick={() => void device.unpair().then(refresh)}>
            desemparelhar
          </button>
        </div>
      ) : (
        <>
          <p className="muted">
            Emparelhado, o BAIO pode ler e usar as janelas deste PC quando lho pedires. Nunca toca em terminais, gestores
            de palavras-passe nem no sistema do banco; pede o teu sim antes de apagar, pagar ou enviar; e paras tudo com
            o botão PARAR, Ctrl+Alt+P ou mexendo no rato.
          </p>
          <button type="button" onClick={() => void pair()}>
            Emparelhar este PC
          </button>
        </>
      )}
      <h4>Pastas autorizadas</h4>
      <p className="muted">Onde o BAIO pode escrever, mover ou apagar ficheiros (sempre com o teu sim).</p>
      <ul className="folders">
        {folders.map((f) => (
          <li key={f}>
            <code>{f}</code>{" "}
            <button type="button" className="link" onClick={() => void save({ pc_folders: folders.filter((x) => x !== f) })}>
              tirar
            </button>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => void addFolder()} disabled={folders.length >= 10}>
        Juntar pasta
      </button>
      {error && <p className="settings-error">{error}</p>}
    </section>
  );
}
