"use client";

/**
 * The files the agent wrote in this conversation's work folder (a project's
 * conversations share theirs): download any; a web page also opens in the panel at the
 * right (artifact-panel.tsx).
 */

import { AppWindow, Download, FileText } from "lucide-react";

import { fileName, isPage, type WorkFile } from "@/components/artifact-panel";
import { download } from "@/lib/api";

export function ChatFiles({
  chatId,
  files,
  onOpen,
}: {
  chatId: string;
  files: WorkFile[];
  onOpen: (path: string) => void;
}) {
  if (!files.length) return null;
  return (
    <div className="mb-3 flex flex-wrap gap-1.5">
      {files.slice(0, 12).map((f) => (
        <span key={f.path} className="flex items-center gap-1 rounded-full border bg-card py-0.5 pr-1 pl-2.5 text-xs">
          <FileText className="size-3 shrink-0 text-muted-foreground" />
          <span className="max-w-48 truncate">{f.path}</span>
          {isPage(f.path) && (
            <button onClick={() => onOpen(f.path)} title="Abrir ao lado" className="rounded-full p-1 hover:bg-accent">
              <AppWindow className="size-3" />
            </button>
          )}
          <button
            onClick={() => void download(`/chats/${chatId}/files/${f.path}`, fileName(f.path))}
            title="Descarregar"
            className="rounded-full p-1 hover:bg-accent"
          >
            <Download className="size-3" />
          </button>
        </span>
      ))}
    </div>
  );
}
