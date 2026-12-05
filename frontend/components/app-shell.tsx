"use client";

/**
 * Everything behind the login: the session, the sidebar with the
 * conversations, and the page beside it.
 *
 * Browser-only (`use(browser())`): the session lives in localStorage, so the
 * server can't know who is looking. The layout around it shows a splash
 * until the browser takes over. No session: back to /login.
 */

import { useRouter } from "next/navigation";
import { createContext, type ReactNode, use, useCallback, useEffect, useState } from "react";
import { browser } from "react-dom";

import { AppSidebar } from "@/components/app-sidebar";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { api, type Chat, type Model } from "@/lib/api";
import { deleteSession, getSession, type Session } from "@/lib/auth";

interface App {
  session: Session;
  chats: Chat[] | null; // null while loading
  models: Model[];
  reloadChats: () => Promise<void>;
  /** A chat changed here (new title, new answer): update the sidebar without a reload. */
  touchChat: (chat: Partial<Chat> & { id: string }) => void;
  logout: () => void;
}

const AppContext = createContext<App | null>(null);

export function useApp(): App {
  const app = use(AppContext);
  if (!app) throw new Error("useApp fora do AppShell");
  return app;
}

export function AppShell({ children }: { children: ReactNode }) {
  use(browser("A sessão vive no localStorage."));
  const router = useRouter();
  const [session] = useState(getSession);
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [models, setModels] = useState<Model[]>([]);

  const reloadChats = useCallback(async () => {
    try {
      setChats(await api<Chat[]>("/chats"));
    } catch {
      setChats((c) => c ?? []);
    }
  }, []);

  const touchChat = useCallback((chat: Partial<Chat> & { id: string }) => {
    setChats((list) => {
      if (!list) return list;
      const old = list.find((c) => c.id === chat.id);
      const merged = { ...(old as Chat), ...chat, updated_at: new Date().toISOString() };
      return [merged, ...list.filter((c) => c.id !== chat.id)];
    });
  }, []);

  const logout = useCallback(() => {
    deleteSession();
    router.replace("/login");
  }, [router]);

  useEffect(() => {
    if (!session) router.replace("/login");
    else {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- loading data from the API
      void reloadChats();
      api<Model[]>("/chats/models").then(setModels, () => {});
    }
  }, [session, router, reloadChats]);

  if (!session) return <Splash />;

  return (
    <AppContext value={{ session, chats, models, reloadChats, touchChat, logout }}>
      <SidebarProvider>
        <AppSidebar />
        <SidebarInset className="h-svh overflow-hidden">{children}</SidebarInset>
      </SidebarProvider>
    </AppContext>
  );
}

export function Splash() {
  return (
    <div className="flex h-svh items-center justify-center">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
    </div>
  );
}
