import { SettingsPage } from "@/components/settings-page";

// Rendered by the browser-only shell (components/app-shell.tsx): there is no
// server render of this page to validate as instant.
export const instant = false;

export default function Page() {
  return <SettingsPage />;
}
