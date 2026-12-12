import { statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// The backend API (notes, props, board, presence, voice tokens). In dev Vite
// proxies /api to it; the built app is proxied by electron/main.mjs.
// This computer's files never go through it: electron/files.mjs serves them.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const SRC = here("./src");
const FRONTEND = here("../frontend");
const EXTENSIONS = ["", ".ts", ".tsx", "/index.ts", "/index.tsx"];

/**
 * `@/x`: this app's src/x if it has one, else the web app's frontend/x. The
 * web app (frontend/) runs here as it is, with its own `@/` imports; the few
 * files the desktop does its own way (lib/auth.ts, the sidebar's extra
 * button) sit at the same path in src/ and win. tsconfig.json says the same.
 */
function sourceFirst(): Plugin {
  const isFile = (p: string) => statSync(p, { throwIfNoEntry: false })?.isFile() ?? false;
  const find = (base: string, rest: string) => EXTENSIONS.map((ext) => `${base}/${rest}${ext}`).find(isFile);
  return {
    name: "desktop-then-frontend",
    enforce: "pre",
    resolveId(id) {
      if (!id.startsWith("@/")) return null;
      const rest = id.slice(2);
      return find(SRC, rest) ?? find(FRONTEND, rest) ?? null;
    },
  };
}

export default defineConfig({
  plugins: [sourceFirst(), react(), tailwindcss()],
  base: "/", // the web app's routes (/chat/42) need absolute asset paths
  resolve: {
    alias: {
      // code shared with the web app (the voice client): ../shared
      "@shared": here("../shared"),
      // the web app's Next.js router, done with the History API (src/web/)
      "next/link": here("./src/web/link.tsx"),
      "next/navigation": here("./src/web/navigation.ts"),
    },
    // the web app's files find their packages in frontend/node_modules: one React for both
    dedupe: ["react", "react-dom", "lucide-react"],
  },
  server: {
    host: "127.0.0.1", // WSL forwards it: the Windows side reaches it at localhost too
    port: 5173,
    strictPort: true,
    fs: { allow: [".", "../shared", "../frontend"] },
    proxy: { "/api": { target: BACKEND_URL, rewrite: (p) => p.replace(/^\/api/, "/api/v1") } },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "esnext",
    rollupOptions: {
      // the web app's "use client" lines mean nothing outside Next.js
      onwarn(warning, warn) {
        if (warning.code !== "MODULE_LEVEL_DIRECTIVE") warn(warning);
      },
    },
  },
});
