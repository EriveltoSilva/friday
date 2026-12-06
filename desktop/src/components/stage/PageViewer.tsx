/**
 * A file of the user's on the server, shown on the stage (the voice's open_file): a
 * page from a past conversation runs in a sandboxed frame (its own origin: no session,
 * no app, no storage) with a content policy that stops it from talking to any server,
 * like the web's artifacts; any other text file is shown as text. It closes with its
 * X, Escape, or when the assistant clears the screen.
 */

import { useEffect, useState } from "react";
import { API_BASE } from "@/lib/stage/api";
import type { Shown } from "@/lib/stage/talk";

const POLICY =
  "default-src 'none'; style-src 'unsafe-inline' data:; script-src 'unsafe-inline'; " +
  "img-src data: blob: https:; font-src data:; media-src data: blob:";

function withPolicy(html: string): string {
  const meta = `<meta http-equiv="Content-Security-Policy" content="${POLICY}">`;
  const head = /<head[^>]*>/i.exec(html);
  return head ? html.slice(0, head.index + head[0].length) + meta + html.slice(head.index + head[0].length) : meta + html;
}

export function PageViewer({ file, onClose }: { file: Shown; onClose: () => void }) {
  const [loaded, setLoaded] = useState<{ key: string; text?: string; error?: string } | null>(null);
  const key = `${file.area}/${file.path}`;

  useEffect(() => {
    // the session (Authorization) is added by the Electron main process
    const url = `${API_BASE}/me/files?${new URLSearchParams({ area: file.area, path: file.path })}`;
    fetch(url, { cache: "no-store" })
      .then(async (res) => (res.ok ? setLoaded({ key, text: await res.text() }) : setLoaded({ key, error: `não consegui abrir (HTTP ${res.status})` })))
      .catch(() => setLoaded({ key, error: "o servidor não respondeu" }));
  }, [file.area, file.path, key]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const shown = loaded?.key === key ? loaded : null;
  return (
    <div className="stage-viewer" role="dialog" aria-label={file.name}>
      <div className="viewer-bar">
        <span>{file.name}</span>
        <small>pré-visualização isolada</small>
        <button type="button" onClick={onClose} aria-label="Fechar">
          ✕
        </button>
      </div>
      {shown?.error ? (
        <p className="viewer-note error">{shown.error}</p>
      ) : shown?.text === undefined ? (
        <p className="viewer-note">a abrir…</p>
      ) : file.page ? (
        <iframe title={file.name} sandbox="allow-scripts" referrerPolicy="no-referrer" srcDoc={withPolicy(shown.text)} />
      ) : (
        <pre>{shown.text}</pre>
      )}
    </div>
  );
}
