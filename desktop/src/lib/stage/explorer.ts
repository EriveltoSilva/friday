/**
 * The file explorer's look: DOM builders for the window, the folder list
 * and the file viewers. No state and no gestures here: the engine decides
 * WHAT to show, these functions only build it.
 *
 * Anything tappable carries `data-act` (and `data-arg`): the engine finds
 * it under the finger with elementFromPoint, so buttons need no listeners
 * and work the same for a pinch tap and a mouse click.
 */

import type { FsEntry, FsListing, FsPlace } from "./api";

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, text = "", className = ""): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

/** A hand-sized button. `act` is what the engine does when it is tapped. */
export function btn(act: string, label: string, opts: { arg?: string; title?: string; cls?: string } = {}): HTMLDivElement {
  const b = el("div", label, `btn ${opts.cls ?? ""}`.trim());
  b.dataset.act = act;
  if (opts.arg != null) b.dataset.arg = opts.arg;
  if (opts.title) b.title = opts.title;
  return b;
}

// ---------------------------------------------------------------- the window

export interface ExplorerParts {
  back: HTMLDivElement;
  fwd: HTMLDivElement;
  up: HTMLDivElement;
  crumbs: HTMLDivElement;
  places: HTMLDivElement;
  scroll: HTMLDivElement; // the moving content (translated by the engine)
  sbar: HTMLDivElement; // scroll position indicator
  status: HTMLSpanElement;
  actions: HTMLDivElement;
}

/**
 *   [◀][▶][▲][⌂]  / home / me / docs            [✕]   <- bar: pinch here to move
 *   (Início) (Documentos) (Transferências) (C:) ...    <- places
 *   ┌───────────────────────────────────────────┐
 *   │ rows / file content (scrolls)            ▐│
 *   └───────────────────────────────────────────┘
 *   12 pastas · 30 ficheiros          [ocultos]       <- foot
 */
export function buildExplorer(root: HTMLDivElement): ExplorerParts {
  const bar = el("div", "", "bar");
  const tools = el("div", "", "tools");
  const back = btn("back", "◀", { title: "voltar" });
  const fwd = btn("fwd", "▶", { title: "avançar" });
  const up = btn("up", "▲", { title: "pasta acima" });
  tools.append(back, fwd, up, btn("home", "⌂", { title: "início" }));
  const crumbs = el("div", "", "crumbs");
  bar.append(tools, crumbs, btn("close", "✕", { title: "fechar", cls: "close" }));

  const places = el("div", "", "places");
  const body = el("div", "", "body");
  const scroll = el("div", "", "scroll");
  const sbar = el("div", "", "sbar");
  sbar.append(el("i"));
  body.append(scroll, sbar);

  const foot = el("div", "", "foot");
  const status = el("span", "", "status");
  const actions = el("div", "", "actions");
  foot.append(status, actions);

  root.append(bar, places, body, foot);
  return { back, fwd, up, crumbs, places, scroll, sbar, status, actions };
}

// ---------------------------------------------------------------- paths
// The app serves Windows paths (C:\Users\...), the backend Linux ones (/home/...).

/** A path's root and folders, for "/a/b" and "C:\a\b" alike. */
export function splitPath(p: string): { root: string; parts: string[]; sep: string } {
  const win = /^([A-Za-z]:)[\\/]?(.*)$/.exec(p);
  if (win) return { root: `${win[1].toUpperCase()}\\`, parts: win[2].split(/[\\/]/).filter(Boolean), sep: "\\" };
  return { root: "/", parts: p.split("/").filter(Boolean), sep: "/" };
}

const joinPath = (root: string, parts: string[], sep: string) => root + parts.join(sep);

export function parentOf(p: string): string {
  const { root, parts, sep } = splitPath(p);
  return joinPath(root, parts.slice(0, -1), sep);
}

export const isRoot = (p: string) => splitPath(p).parts.length === 0;

export function baseName(p: string): string {
  const { root, parts } = splitPath(p);
  return parts[parts.length - 1] ?? root;
}

/** Is `p` the folder `base` or inside it? (Windows: case doesn't matter.) */
function inside(p: string, base: string): boolean {
  const { sep } = splitPath(base);
  const fold = (s: string) => (sep === "\\" ? s.toLowerCase() : s);
  const b = fold(base.endsWith(sep) ? base : base + sep);
  return fold(p) === fold(base) || fold(p).startsWith(b);
}

/** The path as tappable segments; long paths keep their last folders. */
export function renderCrumbs(container: HTMLElement, path: string): void {
  const { root, parts, sep } = splitPath(path);
  const nodes: HTMLElement[] = [btn("go", root.replace(/\\$/, ""), { arg: root, cls: "crumb" })];
  const first = Math.max(0, parts.length - 4);
  if (first > 0) nodes.push(el("span", "…", "sep"));
  parts.forEach((name, i) => {
    if (i < first) return;
    if (nodes.length > 1) nodes.push(el("span", "›", "sep"));
    const target = joinPath(root, parts.slice(0, i + 1), sep);
    // the last segment is where you are: shown, not tappable
    nodes.push(i === parts.length - 1 ? el("span", name, "crumb here") : btn("go", name, { arg: target, cls: "crumb" }));
  });
  container.replaceChildren(...nodes);
}

export function renderPlaces(container: HTMLElement, places: FsPlace[], current: string): void {
  container.replaceChildren(
    ...places.map((p) =>
      btn("go", p.title, { arg: p.path, cls: inside(current, p.path) ? "chip near" : "chip" }),
    ),
  );
  // only the closest place is lit (Início and Raiz both contain everything)
  const near = [...container.querySelectorAll<HTMLElement>(".near")];
  near.sort((a, b) => (b.dataset.arg?.length ?? 0) - (a.dataset.arg?.length ?? 0));
  near.slice(1).forEach((n) => n.classList.remove("near"));
}

// ---------------------------------------------------------------- folder list

export function renderRows(listing: FsListing): HTMLElement[] {
  if (!listing.entries.length) {
    return [el("div", listing.hidden ? "só ficheiros ocultos aqui" : "pasta vazia", "empty")];
  }
  return listing.entries.map((e, i) => {
    const row = el("div", "", `frow k-${e.kind}`);
    row.dataset.act = "entry";
    row.dataset.arg = String(i);
    row.append(badge(e), el("span", e.name, "fname"), el("span", meta(e), "fmeta"));
    return row;
  });
}

function badge(e: FsEntry): HTMLElement {
  const ext = e.dir ? "" : (e.name.includes(".") ? e.name.split(".").pop()! : "").slice(0, 4).toUpperCase();
  return el("span", e.dir ? "" : ext || "·", `fbadge k-${e.kind}`);
}

function meta(e: FsEntry): string {
  const when = e.mtime ? formatDate(e.mtime) : "";
  return e.dir ? when : [formatSize(e.size), when].filter(Boolean).join(" · ");
}

export function formatSize(n: number | null): string {
  if (n == null) return "";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v < 10 && i ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}

function formatDate(t: number): string {
  const d = new Date(t * 1000);
  const today = new Date();
  if (d.toDateString() === today.toDateString()) {
    return d.toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" });
  }
  const sameYear = d.getFullYear() === today.getFullYear();
  return d.toLocaleDateString("pt-PT", { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

export function listingStatus(listing: FsListing): string {
  const dirs = listing.entries.filter((e) => e.dir).length;
  const files = listing.entries.length - dirs;
  const parts = [`${dirs} pastas`, `${files} ficheiros`];
  if (listing.hidden) parts.push(`${listing.hidden} ocultos`);
  if (listing.truncated) parts.push("lista cortada");
  return parts.join(" · ");
}

// ---------------------------------------------------------------- file viewers

/** Plain text and code: monospace, long lines wrap so nothing is cut off. */
export function textView(text: string, truncated: boolean): HTMLElement[] {
  const pre = el("pre", text || "(ficheiro vazio)", "code");
  return truncated ? [pre, el("div", "… ficheiro grande: só o primeiro 1 MB é mostrado", "note")] : [pre];
}

/** Minimal, safe markdown: headings, **bold**, `code`, lists and fences. Built as DOM, never innerHTML. */
export function markdownView(text: string): HTMLElement[] {
  const out: HTMLElement[] = [];
  let fence: string[] | null = null;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) {
      if (fence) {
        out.push(el("pre", fence.join("\n"), "mdcode"));
        fence = null;
      } else fence = [];
      continue;
    }
    if (fence) {
      fence.push(line);
      continue;
    }
    const heading = /^(#{1,6}) (.*)$/.exec(line);
    if (heading) {
      out.push(inline(heading[2], `md h${Math.min(heading[1].length, 3)}`));
    } else if (/^\s*[-*] /.test(line)) {
      out.push(inline("• " + line.replace(/^\s*[-*] /, ""), "md li"));
    } else if (!line.trim()) {
      out.push(el("div", "", "md gap"));
    } else {
      out.push(inline(line, "md p"));
    }
  }
  if (fence) out.push(el("pre", fence.join("\n"), "mdcode"));
  return out;
}

function inline(text: string, className: string): HTMLElement {
  const node = el("div", "", className);
  // split on **bold** and `code`, keeping the delimiters' content
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
    if (!part) continue;
    if (part.startsWith("**") && part.endsWith("**")) node.append(el("b", part.slice(2, -2)));
    else if (part.startsWith("`") && part.endsWith("`")) node.append(el("code", part.slice(1, -1)));
    else node.append(document.createTextNode(part));
  }
  return node;
}

export function imageView(url: string, name: string): HTMLElement[] {
  const img = Object.assign(el("img", "", "fimg"), { src: url, alt: name, draggable: false });
  return [img];
}

/** Video / audio: a big play button, since hands can't hit native controls. */
export function playerView(url: string, kind: "video" | "audio"): HTMLElement[] {
  const media = Object.assign(el(kind, "", kind === "video" ? "fvideo" : "faudio"), {
    src: url,
    autoplay: true,
    loop: kind === "video",
    playsInline: true,
    preload: "metadata",
  });
  const wrap = el("div", "", "player");
  wrap.dataset.act = "play";
  const big = el("div", "❚❚", "playbtn");
  wrap.append(media, big);
  const sync = () => (big.textContent = media.paused ? "▶" : "❚❚");
  media.addEventListener("play", sync);
  media.addEventListener("pause", sync);
  return [wrap];
}

/** Anything the screen can't show: its facts and the way out to the system. */
export function binaryView(e: FsEntry, reason: string): HTMLElement[] {
  const box = el("div", "", "binary");
  box.append(
    el("div", e.name, "bname"),
    el("div", [formatSize(e.size), reason].filter(Boolean).join(" · "), "bmeta"),
    btn("system", "↗  abrir no computador", { cls: "wide" }),
  );
  return [box];
}

const PDF_MAX_PAGES = 60;

/**
 * Render a PDF's pages as canvases (pdf.js), one after another, so the
 * pane scrolls them like any other content. `alive()` stops the work when
 * the person has moved on.
 */
export async function renderPdf(url: string, into: HTMLElement, alive: () => boolean): Promise<number> {
  const pdfjs = await import("pdfjs-dist");
  pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
  const task = pdfjs.getDocument({ url });
  const doc = await task.promise;
  const total = doc.numPages;
  const width = into.clientWidth || 720;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const pages = Math.min(total, PDF_MAX_PAGES);
  for (let n = 1; n <= pages && alive(); n++) {
    const page = await doc.getPage(n);
    const viewport = page.getViewport({ scale: (width * dpr) / page.getViewport({ scale: 1 }).width });
    const canvas = el("canvas", "", "pdfpage");
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    await page.render({ canvas, viewport }).promise;
    if (n === 1) into.replaceChildren(); // drop the "loading" note
    into.append(canvas);
  }
  if (total > pages && alive()) {
    into.append(el("div", `… mais ${total - pages} páginas — abre no computador para ler o resto`, "note"));
  }
  void task.destroy();
  return total;
}
