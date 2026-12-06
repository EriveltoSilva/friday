"use client";

/**
 * The web pages the agent made in a conversation, as artifacts: a card under the answer
 * that wrote each one, and a panel at the right of the conversation that slides in with
 * the page running in it (the same safe frame as the preview: no access to the session,
 * no network). It closes with its X, Escape, or the button at the top of the conversation.
 */

import { AppWindow, Download, X } from "lucide-react";
import { useEffect, useState } from "react";

import { withPolicy } from "@/components/page-preview";
import { download, getText, type ToolUse } from "@/lib/api";
import { cn } from "@/lib/utils";

export interface WorkFile {
  path: string;
  bytes: number;
}

export const isPage = (path: string) => /\.html?$/i.test(path);
export const fileName = (path: string) => path.split("/").pop() || path;

/** The pages an answer wrote (its write_file calls), as paths of the conversation's files.
 * A tool's label has only the file's name, so the newest file with that name is it. */
export function pagesWritten(tools: ToolUse[] | undefined, files: WorkFile[]): string[] {
  const found: string[] = [];
  for (const t of tools ?? []) {
    if (t.name !== "write_file" || t.status !== "done") continue;
    const name = t.label.replace(/^Escrevi\s+/i, "").trim();
    if (!isPage(name)) continue;
    const file = files.findLast((f) => f.path === name || f.path.endsWith("/" + name));
    if (file && !found.includes(file.path)) found.push(file.path);
  }
  return found;
}

export function ArtifactCard({ path, active, onOpen }: { path: string; active: boolean; onOpen: () => void }) {
  return (
    <button
      onClick={onOpen}
      className={cn(
        "mt-3 flex w-full max-w-md items-center gap-3 rounded-xl border bg-card px-3 py-2.5 text-left transition hover:bg-accent",
        active && "border-brand/60",
      )}
    >
      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg border bg-background">
        <AppWindow className="size-4 text-muted-foreground" />
      </span>
      <span className="min-w-0">
        <span className="block truncate text-sm font-medium">{fileName(path)}</span>
        <span className="block text-xs text-muted-foreground">Página web · {active ? "aberta ao lado" : "abrir"}</span>
      </span>
    </button>
  );
}

export function ArtifactPanel({
  chatId,
  path,
  open,
  version,
  onClose,
}: {
  chatId: string;
  path: string | null;
  open: boolean;
  version: number; // the files changed (the agent rewrote the page): load it again
  onClose: () => void;
}) {
  const [page, setPage] = useState<{
    path: string;
    html?: string;
    error?: string;
  } | null>(null);
  const url = path ? `/chats/${chatId}/files/${path}` : null;

  useEffect(() => {
    if (!url || !path) return;
    getText(url).then(
      (html) => setPage({ path, html }),
      (e: unknown) => setPage({ path, error: e instanceof Error ? e.message : String(e) }),
    );
  }, [url, path, version]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const shown = page && page.path === path ? page : null;
  return (
    <aside
      aria-hidden={!open}
      className={cn(
        // a column at the right on wide screens, the whole screen on a phone; it slides
        "fixed inset-0 z-40 flex flex-col overflow-hidden bg-background transition-transform duration-300 ease-out md:static md:z-auto md:shrink-0 md:border-l md:transition-[width,transform]",
        open ? "translate-x-0 md:w-[48%]" : "pointer-events-none translate-x-full md:w-0 md:border-l-0",
      )}
    >
      <div className="flex h-12 shrink-0 items-center gap-2 border-b px-3 text-sm">
        <AppWindow className="size-4 shrink-0 text-muted-foreground" />
        <span className="truncate font-medium">{path ? fileName(path) : ""}</span>
        <span className="hidden shrink-0 text-xs text-muted-foreground lg:inline">pré-visualização isolada</span>
        {url && path && (
          <button
            onClick={() => void download(url, fileName(path))}
            title="Descarregar"
            className="ml-auto rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
          >
            <Download className="size-4" />
          </button>
        )}
        <button
          onClick={onClose}
          title="Fechar"
          className={cn(
            "rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground",
            !url && "ml-auto",
          )}
        >
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">
        {shown?.error ? (
          <p className="p-4 text-sm text-destructive">{shown.error}</p>
        ) : shown?.html === undefined ? (
          <p className="p-4 text-sm text-muted-foreground">{path ? "A abrir..." : ""}</p>
        ) : (
          <iframe
            key={`${shown.path}:${version}`}
            title={fileName(shown.path)}
            sandbox="allow-scripts"
            referrerPolicy="no-referrer"
            srcDoc={withPolicy(shown.html)}
            className="h-full w-full bg-white"
          />
        )}
      </div>
    </aside>
  );
}
