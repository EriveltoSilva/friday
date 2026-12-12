/**
 * A web page the agent made, shown safely: in a sandboxed frame (scripts run, but in an
 * origin of their own: no access to the session, the app or its storage; no forms,
 * pop-ups or navigation of this page), with a content policy that stops it from
 * talking to any server. The page is fetched with the session and handed over as text.
 */

import { Download, X } from "lucide-react";
import { useEffect, useState } from "react";

import { download, getText } from "@/lib/api";

// a NUL or a replacement character early on: a binary file, not text to show
// eslint-disable-next-line no-control-regex -- looking for exactly that byte
const BINARY = /[\u0000\uFFFD]/;

const POLICY =
  "default-src 'none'; style-src 'unsafe-inline' data:; script-src 'unsafe-inline'; " +
  "img-src data: blob: https:; font-src data:; media-src data: blob:";

/** The page with the content policy as its first element in <head>. */
export function withPolicy(html: string): string {
  const meta = `<meta http-equiv="Content-Security-Policy" content="${POLICY}">`;
  const head = /<head[^>]*>/i.exec(html);
  return head ? html.slice(0, head.index + head[0].length) + meta + html.slice(head.index + head[0].length) : meta + html;
}

export const isPage = (path: string) => /\.html?$/i.test(path);

export function PagePreview({
  path,
  name,
  onClose,
  plain = false,
}: {
  path: string;
  name: string;
  onClose: () => void;
  plain?: boolean; // not a page: shown as text
}) {
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getText(path).then(setHtml, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [path]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-black/70 p-4" onClick={onClose}>
      <div className="mx-auto flex h-full w-full max-w-6xl flex-col overflow-hidden rounded-2xl border bg-card" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b px-4 py-2 text-sm">
          <span className="truncate font-medium">{name}</span>
          <span className="text-xs text-muted-foreground">pré-visualização isolada</span>
          <button
            onClick={() => void download(path, name)}
            title="Descarregar"
            className="ml-auto rounded-md p-1.5 text-muted-foreground hover:bg-accent"
          >
            <Download className="size-4" />
          </button>
          <button onClick={onClose} title="Fechar" className="rounded-md p-1.5 text-muted-foreground hover:bg-accent">
            <X className="size-4" />
          </button>
        </div>
        {error ? (
          <p className="p-4 text-sm text-destructive">{error}</p>
        ) : html === null ? (
          <p className="p-4 text-sm text-muted-foreground">A abrir...</p>
        ) : plain && BINARY.test(html.slice(0, 4000)) ? (
          <p className="p-4 text-sm text-muted-foreground">Este ficheiro não se mostra aqui: descarrega-o.</p>
        ) : plain ? (
          <pre className="flex-1 overflow-auto p-4 text-xs whitespace-pre-wrap">{html}</pre>
        ) : (
          <iframe
            title={name}
            sandbox="allow-scripts"
            referrerPolicy="no-referrer"
            srcDoc={withPolicy(html)}
            className="h-full w-full flex-1 bg-white"
          />
        )}
      </div>
    </div>
  );
}
