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
import { FirstRun } from "@/components/first-run";
import { api, type Chat, type Model, type Project } from "@/lib/api";
import { deleteSession, getSession, type Session } from "@/lib/auth";

interface App {
  session: Session;
  chats: Chat[] | null; // null while loading
  models: Model[];
  /** The model new conversations use (the user's last choice, else the server's default). */
  model: string | null;
  setModel: (id: string) => void;
  projects: Project[];
  reloadProjects: () => Promise<void>;
  reloadChats: () => Promise<void>;
  /** A chat changed here (new title, new answer): update the sidebar without a reload. */
  touchChat: (chat: Partial<Chat> & { id: string }) => void;
  logout: () => void;
}

const AppContext = createContext<App | null>(null);
const MODEL_KEY = "model";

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
  const [chosen, setChosen] = useState<string | null>(() => localStorage.getItem(MODEL_KEY));
  const [projects, setProjects] = useState<Project[]>([]);

  // the user's choice while it can still run here; otherwise the default
  const usable = models.find((m) => m.id === chosen && m.available);
  const model = usable?.id ?? models.find((m) => m.default)?.id ?? null;
  const setModel = useCallback((id: string) => {
    localStorage.setItem(MODEL_KEY, id);
    setChosen(id);
  }, []);

  const reloadProjects = useCallback(async () => {
    try {
      setProjects(await api<Project[]>("/projects"));
    } catch {
      /* the sidebar just shows none */
    }
  }, []);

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
      void reloadProjects();
      api<Model[]>("/chats/models").then(setModels, () => {});
    }
  }, [session, router, reloadChats, reloadProjects]);

  if (!session) return <Splash />;

  return (
    <AppContext
      value={{ session, chats, models, model, setModel, projects, reloadProjects, reloadChats, touchChat, logout }}
    >
      <SidebarProvider>
        <AppSidebar />
        <SidebarInset className="h-svh overflow-hidden">{children}</SidebarInset>
      </SidebarProvider>
      <FirstRun />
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
