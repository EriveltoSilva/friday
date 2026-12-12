/**
 * The desktop's window: the web app (frontend/, as in the browser) and,
 * under it, the stage. The stage starts with the app and never stops while
 * someone is logged in: the camera stays on, so 🤘 switches between the two
 * from either side. In the web view the stage only watches for 🤘 (its keys,
 * mouse and other gestures are off); the "Palco" button in the sidebar opens
 * it too.
 *
 * Before the login: the web app's own login and sign-up pages.
 */

import { Suspense, useEffect, useState, useSyncExternalStore } from "react";

import { AppShell, Splash } from "@/components/app-shell";
import Stage from "@/components/stage/Stage";
import { loadSession, sessionSnapshot, subscribeSession } from "@/lib/auth";
import { setMode, toggleMode, useMode } from "@/web/mode";
import { usePathname } from "@/web/navigation";
import { matchRoute } from "@/web/route-paths";
import { AppPage, AuthPage } from "@/web/routes";
import "./web/web.css";
import "./base.css";

export default function DesktopApp() {
  const [loaded, setLoaded] = useState(false);
  const session = useSyncExternalStore(subscribeSession, sessionSnapshot);
  const route = matchRoute(usePathname())?.name;
  const mode = useMode();

  useEffect(() => {
    void loadSession().finally(() => setLoaded(true));
  }, []);

  if (!loaded) return <Splash />;
  if (!session) return <AuthPage route={route} />;
  const away = mode === "web";
  return (
    <>
      <div className="fixed inset-0 isolate z-0" inert={away}>
        <Stage away={away} onRock={toggleMode} onLeave={() => setMode("web")} />
      </div>
      <div className="fixed inset-0 isolate z-10 bg-background" hidden={!away}>
        <Suspense fallback={<Splash />}>
          <AppShell>
            <AppPage route={route} />
          </AppShell>
        </Suspense>
      </div>
    </>
  );
}
