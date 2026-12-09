/** A page that isn't a conversation: a title bar and a centred column (the web app's PageFrame). */

import type { ReactNode } from "react";

import { SidebarTrigger } from "./ui/sidebar";

export function PageFrame({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex h-full flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 px-3">
        <SidebarTrigger className="md:hidden" />
        <h1 className="truncate text-sm font-medium text-foreground/90">{title}</h1>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-1">{actions}</div>
      </header>
      <div className="flex-1 overflow-y-auto px-4">
        <div className="mx-auto max-w-3xl pt-4 pb-16">{children}</div>
      </div>
    </div>
  );
}

export const field = "w-full rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus:border-brand/50";
