// npm run dev: the Vite dev server here in WSL + the app on Windows pointed at it.
// Closing the app window stops the dev server too.
import { spawn } from "node:child_process";
import { createServer } from "vite";

const server = await createServer();
await server.listen();
server.printUrls();

const app = spawn("bash", ["scripts/win.sh", "dev", "http://localhost:5173"], { stdio: "inherit" });
app.on("exit", async (code) => {
  await server.close();
  process.exit(code ?? 0);
});
process.on("SIGINT", () => app.kill());
