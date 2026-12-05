"use client";

/**
 * The start page: the ring, a greeting and the composer. Sending creates
 * the conversation and opens it; the question travels in sessionStorage
 * and the chat page asks it (so the answer streams there).
 */

import { useRouter } from "next/navigation";
import { useState } from "react";

import { useApp } from "@/components/app-shell";
import { Composer } from "@/components/composer";
import { Ring } from "@/components/ring";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { type Chat, PENDING, post } from "@/lib/api";

function greeting(name: string): string {
  const h = new Date().getHours();
  const hello = h < 5 ? "Boa noite" : h < 12 ? "Bom dia" : h < 20 ? "Boa tarde" : "Boa noite";
  return `${hello}, ${name.split(" ")[0]}`;
}

export function Home() {
  const { session, reloadChats } = useApp();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function start(question: string) {
    setBusy(true);
    setError("");
    try {
      const chat = await post<Chat>("/chats", {});
      sessionStorage.setItem(PENDING + chat.id, question);
      void reloadChats();
      router.push(`/chat/${chat.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <div className="relative flex h-full flex-col">
      <SidebarTrigger className="absolute top-3 left-3 md:hidden" />
      <div className="flex flex-1 flex-col items-center justify-center px-4 pb-[12vh]">
        <Ring size={200} state={busy ? "thinking" : "idle"} className="-mb-2" />
        <h1 className="mb-8 text-center font-serif text-3xl text-foreground/90 sm:text-4xl">
          {greeting(session.fullName)}
        </h1>
        <div className="w-full max-w-2xl">
          <Composer onSend={start} busy={busy} />
          {error && <p className="mt-3 text-center text-sm text-destructive">{error}</p>}
        </div>
      </div>
    </div>
  );
}
