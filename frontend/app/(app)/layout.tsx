import { Suspense } from "react";

import { AppShell, Splash } from "@/components/app-shell";

/** The pages behind the login (/, /chat/[id]): the shell renders in the browser only. */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<Splash />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
