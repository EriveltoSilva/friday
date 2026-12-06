/**
 * The PC's side of the device protocol (backend/src/devices/hub.py), without Electron:
 * connect.mjs gives it the PC's powers, the tests give it fakes.
 */

/** The marks of a guide placed on the window's controls: by number or by name. */
export function guideMarks(controls, marks) {
  const fold = (s) =>
    String(s ?? "")
      .normalize("NFD")
      .replace(/\p{M}/gu, "")
      .toLowerCase()
      .trim();
  const out = [];
  for (const [i, m] of (marks ?? []).entries()) {
    if (!m || typeof m !== "object") continue;
    const want = m.target ?? m.text;
    const n = Number(want);
    const hit = Number.isInteger(n) && n > 0
      ? controls.find((c) => c.n === n)
      : controls.find((c) => fold(c.name) === fold(want)) ?? controls.find((c) => fold(c.name).includes(fold(want)) && fold(want));
    if (hit?.rect) out.push({ rect: hit.rect, label: `${i + 1}. ${String(m.label ?? hit.name ?? "").slice(0, 80)}` });
  }
  return out;
}

/** Answer one message of the server; `deps` are the PC's powers (faked in tests). */
export async function dispatch(msg, deps) {
  const { id, cmd, args = {} } = msg ?? {};
  if (cmd === "stop") return deps.stopAll();
  if (typeof id !== "string") return;
  const controller = new AbortController();
  deps.running.set(id, controller);
  const opts = { signal: controller.signal, onProgress: (ev) => (deps.send({ id, ev }), deps.overlay.step(ev)) };
  let result;
  try {
    if (cmd === "windows" || cmd === "ui") result = await deps.run(cmd, args, opts);
    else if (cmd === "act") {
      deps.overlay.start();
      try {
        result = await deps.run("act", args, opts);
      } finally {
        deps.overlay.end();
      }
    } else if (cmd === "file") result = await deps.file(args);
    else if (cmd === "files") result = await deps.files(args);
    else if (cmd === "open") result = await deps.open(args);
    else if (cmd === "engines") result = await deps.engines();
    else if (cmd === "engine") result = await deps.engine(args, opts);
    // the local model: its pieces of text go back as progress, never to the overlay
    else if (cmd === "llm") result = await deps.llm(args, { signal: controller.signal, onProgress: (ev) => deps.send({ id, ev }) });
    else if (cmd === "capture") result = await deps.run("capture", args, opts);
    else if (cmd === "guide") {
      const seen = await deps.run("ui", { window: args.window }, opts);
      if (seen.ok === false) result = seen;
      else {
        const marks = guideMarks(seen.controls ?? [], args.marks);
        if (marks.length) deps.overlay.guide(marks);
        result = marks.length
          ? { ok: true, shown: marks.length, note: "as marcas ficam no ecrã até o utilizador acabar" }
          : { ok: false, error: "não encontrei nenhum desses controlos na janela" };
      }
    } else result = { ok: false, error: `não conheço o comando «${cmd}»` };
  } catch (e) {
    result = { ok: false, error: e instanceof Error ? e.message : String(e) };
  } finally {
    deps.running.delete(id);
  }
  deps.send({ id, ...result });
}
