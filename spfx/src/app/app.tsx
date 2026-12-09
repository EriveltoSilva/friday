/**
 * The BAIO inside the web part: starts the services, then shows the page the hash names.
 *
 *   <App start={() => boot(...)} />
 *
 * Everything is drawn inside .baio-root (styles/app.css is scoped to it), which fills the
 * window from where it starts down, so a full-page app has no scroll of its own.
 */

import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { BaioApi } from "../api/client";
import type { Services } from "../core/context";
import { messageOf } from "../core/errors";
import { AppShell, Splash } from "./components/app-shell";
import { ChatRoom } from "./components/chat-room";
import { AdminPage } from "./components/admin-page";
import { Home } from "./components/home";
import { MemoryPage } from "./components/memory-page";
import { ProjectPage } from "./components/project-page";
import { MyAgentPage } from "./components/my-agent-page";
import { ProjectsPage } from "./components/projects-page";
import { SettingsPage } from "./components/settings-page";
import { SkillsPage } from "./components/skills-page";
import { TodayPage } from "./components/today-page";
import { PortalContainer } from "./lib/portal";
import { paramOf, useRoute } from "./lib/router";

const MIN_HEIGHT = 560;

function Routes() {
  const { path } = useRoute();
  const chatId = paramOf(path, "/chat/");
  if (chatId) return <ChatRoom key={chatId} id={chatId} />;
  const projectId = paramOf(path, "/projeto/");
  if (projectId) return <ProjectPage key={projectId} id={projectId} />;
  if (path === "/hoje") return <TodayPage />;
  if (path === "/projetos") return <ProjectsPage />;
  if (path === "/memoria") return <MemoryPage />;
  if (path === "/procedimentos") return <SkillsPage />;
  if (path === "/meu-agente") return <MyAgentPage />;
  if (path === "/definicoes") return <SettingsPage />;
  if (path === "/admin") return <AdminPage />;
  return <Home />;
}

/** The root's height: from its top to the bottom of the window (never less than MIN_HEIGHT). */
function useFillWindow(): [React.RefObject<HTMLDivElement>, number] {
  const root = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(MIN_HEIGHT);
  useLayoutEffect(() => {
    const measure = () => {
      const top = (root.current?.getBoundingClientRect().top ?? 0) + window.scrollY;
      setHeight(Math.max(MIN_HEIGHT, window.innerHeight - top));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  return [root, height];
}

export function App({ start }: { start: () => Promise<Services> }) {
  const [api, setApi] = useState<BaioApi | null>(null);
  const [error, setError] = useState("");
  const [root, height] = useFillWindow();
  const [portal, setPortal] = useState<HTMLDivElement | null>(null);

  useEffect(() => {
    start().then(
      (services) => setApi(new BaioApi(services)),
      (e: unknown) => setError(messageOf(e)),
    );
  }, [start]);

  return (
    <div ref={root} className="baio-root dark" style={{ height }}>
      <PortalContainer.Provider value={portal}>
        {error ? <StartError message={error} /> : api ? <AppShell api={api}><Routes /></AppShell> : <Splash />}
      </PortalContainer.Provider>
      <div ref={setPortal} />
    </div>
  );
}

function StartError({ message }: { message: string }) {
  return (
    <section className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
      <h1 className="text-lg font-semibold">O BAIO não conseguiu arrancar</h1>
      <p className="max-w-md text-sm text-muted-foreground">{message}</p>
    </section>
  );
}
