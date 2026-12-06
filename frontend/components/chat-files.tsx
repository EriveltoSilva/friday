"use client";

/**
 * The files the agent wrote in this conversation's work folder (a project's
 * conversations share theirs): download any; a web page also opens in the safe preview.
 */

import { Download, Eye, FileText } from "lucide-react";
import { useEffect, useState } from "react";

import { isPage, PagePreview } from "@/components/page-preview";
import { api, download } from "@/lib/api";

interface WorkFile {
  path: string;
  bytes: number;
}

export function ChatFiles({ chatId, version }: { chatId: string; version: number }) {
  const [files, setFiles] = useState<WorkFile[]>([]);
  const [shown, setShown] = useState<string | null>(null);

  useEffect(() => {
    api<WorkFile[]>(`/chats/${chatId}/files`).then(setFiles, () => setFiles([]));
  }, [chatId, version]);

  if (!files.length) return null;
  const name = (p: string) => p.split("/").pop() || p;
  return (
    <div className="mb-3 flex flex-wrap gap-1.5">
      {files.slice(0, 12).map((f) => (
        <span key={f.path} className="flex items-center gap-1 rounded-full border bg-card py-0.5 pr-1 pl-2.5 text-xs">
          <FileText className="size-3 shrink-0 text-muted-foreground" />
          <span className="max-w-48 truncate">{f.path}</span>
          {isPage(f.path) && (
            <button onClick={() => setShown(f.path)} title="Ver a página" className="rounded-full p-1 hover:bg-accent">
              <Eye className="size-3" />
            </button>
          )}
          <button
            onClick={() => void download(`/chats/${chatId}/files/${f.path}`, name(f.path))}
            title="Descarregar"
            className="rounded-full p-1 hover:bg-accent"
          >
            <Download className="size-3" />
          </button>
        </span>
      ))}
      {shown && (
        <PagePreview path={`/chats/${chatId}/files/${shown}`} name={name(shown)} onClose={() => setShown(null)} />
      )}
    </div>
  );
}
