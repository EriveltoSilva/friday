/**
 * The web app's pages, from frontend/ as they are: what each path in
 * web/route-paths.ts shows. A path the app doesn't have goes to the start page.
 */

import { type ComponentType, createElement } from "react";

import { AdminPage } from "@/components/admin-page";
import { ChatRoom } from "@/components/chat-room";
import { Home } from "@/components/home";
import { MemoryPage } from "@/components/memory-page";
import { MyAgentPage } from "@/components/my-agent-page";
import { ProjectPage } from "@/components/project-page";
import { ProjectsPage } from "@/components/projects-page";
import { SettingsPage } from "@/components/settings-page";
import { SkillsPage } from "@/components/skills-page";
import { TodayPage } from "@/components/today-page";
import LoginPage from "@/app/login/page";
import SignUpPage from "@/app/criar-conta/page";

import type { RouteName } from "./route-paths";

type AuthRoute = "login" | "signup";

const PAGES: Record<Exclude<RouteName, AuthRoute>, ComponentType> = {
  home: Home,
  today: TodayPage,
  myAgent: MyAgentPage,
  projects: ProjectsPage,
  project: ProjectPage,
  chat: ChatRoom,
  memory: MemoryPage,
  skills: SkillsPage,
  settings: SettingsPage,
  admin: AdminPage,
};

/** The page behind the login for `route` (the login pages show the start page once in). */
export function AppPage({ route }: { route: RouteName | undefined }) {
  const page = !route || route === "login" || route === "signup" ? Home : PAGES[route];
  return createElement(page);
}

/** The page before the login: the sign-up page, or the login for any other path. */
export function AuthPage({ route }: { route: RouteName | undefined }) {
  return createElement(route === "signup" ? SignUpPage : LoginPage);
}
