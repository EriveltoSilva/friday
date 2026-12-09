/**
 * Everything on screen: the sidebar with the conversations, and the page beside it. The user is
 * whoever is signed in to SharePoint (Entra): there is no login here.
 *
 *   const { api, chats, reloadChats } = useApp();
 */

import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";

import type { BaioApi } from "../../api/client";
import type { Chat, Model, Project } from "../../api/types";
import { chooseVoice } from "../lib/voice/voice-choice";
import { AppSidebar } from "./app-sidebar";
import { ReminderNotices } from "./reminder-notices";
import { SidebarInset, SidebarProvider } from "./ui/sidebar";

interface App {
  api: BaioApi;
  chats: Chat[] | null; // null while loading
  models: Model[];
  /** The model new conversations use (the user's last choice, else the default). */
  model: string | null;
  setModel: (id: string) => void;
  projects: Project[];
  reloadProjects: () => Promise<void>;
  reloadChats: () => Promise<void>;
  /** A chat changed here (new title, new answer): update the sidebar without a reload. */
  touchChat: (chat: Partial<Chat> & { id: string }) => void;
}

const AppContext = createContext<App | null>(null);
const MODEL_KEY = "baio-model";

export function useApp(): App {
  const app = useContext(AppContext);
  if (!app) throw new Error("useApp fora do AppShell");
  return app;
}

function useChoices(api: BaioApi): Pick<App, "models" | "model" | "setModel"> {
  const [models] = useState<Model[]>(() => api.models());
  const [chosen, setChosen] = useState<string | null>(() => localStorage.getItem(MODEL_KEY));
  // the user's choice while it can still run here; otherwise the default
  const usable = models.find((m) => m.id === chosen && m.available);
  const model = usable?.id ?? models.find((m) => m.default)?.id ?? null;
  const setModel = useCallback((id: string) => {
    localStorage.setItem(MODEL_KEY, id);
    setChosen(id);
  }, []);
  return { models, model, setModel };
}

export function AppShell({ api, children }: { api: BaioApi; children: ReactNode }) {
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const choices = useChoices(api);

  const reloadProjects = useCallback(async () => {
    try {
      setProjects(await api.listProjects());
    } catch {
      /* the sidebar just shows none */
    }
  }, [api]);

  const reloadChats = useCallback(async () => {
    try {
      setChats(await api.listChats());
    } catch {
      setChats((c) => c ?? []);
    }
  }, [api]);

  const touchChat = useCallback((chat: Partial<Chat> & { id: string }) => {
    setChats((list) => {
      if (!list) return list;
      const old = list.find((c) => c.id === chat.id);
      const merged = { ...(old as Chat), ...chat, updated_at: new Date().toISOString() };
      return [merged, ...list.filter((c) => c.id !== chat.id)];
    });
  }, []);

  useEffect(() => {
    void reloadChats();
    void reloadProjects();
  }, [reloadChats, reloadProjects]);

  useEffect(() => {
    // the voice chosen on Definições reads the answers from the start
    api.getSettings().then((s) => chooseVoice({ name: s.voice_name, rate: s.voice_rate }), () => undefined);
  }, [api]);

  return (
    <AppContext.Provider value={{ api, chats, projects, reloadProjects, reloadChats, touchChat, ...choices }}>
      <SidebarProvider>
        <AppSidebar />
        <SidebarInset className="relative h-full overflow-hidden">
          {children}
          <ReminderNotices />
        </SidebarInset>
      </SidebarProvider>
    </AppContext.Provider>
  );
}

export function Splash() {
  return (
    <div className="flex h-full items-center justify-center">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
    </div>
  );
}
