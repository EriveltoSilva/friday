/**
 * The stage only opens with a session: the same account as the web app.
 * Inside the desktop app the main process logs in and keeps the token
 * (electron/session.mjs); in a plain browser (no window.jarvis) the stage
 * opens as before. With the backend down, a saved session still opens it.
 */

import { type FormEvent, type ReactNode, useEffect, useState } from "react";

interface Me {
  username?: string;
  full_name?: string | null;
  offline?: boolean;
}

interface DesktopSession {
  me(): Promise<Me | null>;
  login(username: string, password: string): Promise<{ ok?: true; error?: string }>;
  logout(): Promise<void>;
}

const desktop = typeof window === "undefined" ? undefined : (window as { jarvis?: { session?: DesktopSession } }).jarvis?.session;

export default function Gate({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null | undefined>(desktop ? undefined : {});

  useEffect(() => {
    desktop?.me().then(setMe, () => setMe(null));
  }, []);

  if (me === undefined) return null;
  if (me === null) return <Login onDone={setMe} />;
  return (
    <>
      {children}
      {desktop && (
        <button
          className="session-chip"
          title="Terminar sessão"
          onClick={() => void desktop.logout().then(() => setMe(null))}
        >
          {me.offline ? "Sem ligação ao servidor" : (me.full_name ?? me.username)} · Sair
        </button>
      )}
    </>
  );
}

function Login({ onDone }: { onDone: (me: Me | null) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!desktop) return;
    setBusy(true);
    setError("");
    const r = await desktop.login(username.trim(), password);
    if (r.error) {
      setError(r.error);
      setBusy(false);
    } else onDone(await desktop.me());
  }

  return (
    <form className="login" onSubmit={(e) => void submit(e)}>
      <h1>BAIO</h1>
      <p>Entra com a tua conta do BAIO.</p>
      <input
        autoFocus
        placeholder="Utilizador ou email"
        autoComplete="username"
        value={username}
        onChange={(e) => setUsername(e.target.value)}
      />
      <input
        type="password"
        placeholder="Palavra-passe"
        autoComplete="current-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      {error && <p className="login-error">{error}</p>}
      <button type="submit" disabled={busy || !username.trim() || !password}>
        {busy ? "A entrar..." : "Entrar"}
      </button>
    </form>
  );
}
