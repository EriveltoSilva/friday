import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The backend API (notes, props, board, presence, voice tokens). In dev Vite
// proxies /api to it; the built app is proxied by electron/main.mjs.
// This computer's files never go through it: electron/files.mjs serves them.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "/", // the normal view's routes (/chat/42) need absolute asset paths
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1", // WSL forwards it: the Windows side reaches it at localhost too
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: BACKEND_URL, rewrite: (p) => p.replace(/^\/api/, "/api/v1") } },
  },
  build: { outDir: "dist", emptyOutDir: true, target: "esnext" },
});
