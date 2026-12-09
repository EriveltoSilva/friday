/**
 * What the model streams is not always meant for the user. A `TurnFilter` sits between each
 * model call and the screen and drops, even when split across pieces (backend agents/filters.py):
 *
 * - reasoning that leaks into the text: `<think>…</think>`, `<thought>…</thought>`, and a
 *   planning paragraph under a bold "-ing" heading at the start of a turn;
 * - tool calls written out as text: `[called x {…}]`, `Tool use: …`, `Tool result: …`,
 *   `<tool_call>…</tool_call>`, `print(default_api.x(…))`;
 * - a later turn that only repeats the one before it.
 *
 *   const f = new TurnFilter(previousText);
 *   for (const piece of stream) out = f.push(piece);   // what can be shown now
 *   out = f.flush();                                    // at the end of the turn
 */

const TAGS: [string, string][] = [
  ["<think>", "</think>"],
  ["<thought>", "</thought>"],
  ["<tool_call>", "</tool_call>"],
];
const ECHO_LINE = /^[ \t]*(\[called [\w.-]+[^\n]*\]|Tool (use|result): [^\n]*|print\(default_api\.[^\n]*\))[ \t]*$/;
const ECHO_STARTS = ["[called ", "Tool use: ", "Tool result: ", "print(default_api."];
const PLAN_HEADING = /^\*\*[A-Z][a-z]+ing\b[^*\n]{0,80}\*\*\n\n/;
const PLAN_BODY = /^(I |I'm |My |The user|O utilizador|Vou |Estou a )/;
const PLAN_MAX = 4000;

const norm = (s: string): string => s.replace(/\s+/g, " ").trim().toLowerCase();

/** Drops what is inside the tags; holds a tail that could be the start of a tag. */
class Tags {
  private buf = "";
  private inside: string | null = null; // the closing tag we wait for

  push(text: string): string {
    this.buf += text;
    let out = "";
    while (this.buf) {
      if (this.inside) {
        const end = this.buf.indexOf(this.inside);
        if (end < 0) {
          this.buf = this.buf.slice(-(this.inside.length - 1));
          return out;
        }
        this.buf = this.buf.slice(end + this.inside.length).replace(/^\n+/, "");
        this.inside = null;
        continue;
      }
      const open = this.firstOpen();
      if (open) {
        out += this.buf.slice(0, open.at);
        this.buf = this.buf.slice(open.at).split(">").slice(1).join(">");
        this.inside = open.close;
        continue;
      }
      const hold = this.partialOpen();
      out += this.buf.slice(0, this.buf.length - hold);
      this.buf = this.buf.slice(this.buf.length - hold);
      return out;
    }
    return out;
  }

  private firstOpen(): { at: number; close: string } | null {
    let best: { at: number; close: string } | null = null;
    for (const [open, close] of TAGS) {
      const at = this.buf.indexOf(open);
      if (at >= 0 && (!best || at < best.at)) best = { at, close };
    }
    return best;
  }

  private partialOpen(): number {
    let hold = 0;
    for (const [open] of TAGS) {
      for (let k = 1; k < open.length; k++) if (this.buf.endsWith(open.slice(0, k))) hold = Math.max(hold, k);
    }
    return hold;
  }

  flush(): string {
    const out = this.inside ? "" : this.buf;
    this.buf = "";
    this.inside = null;
    return out;
  }
}

/** Line by line: a whole line that is a tool call written out is dropped. */
class Echo {
  private buf = "";

  private couldBeEcho(line: string): boolean {
    const t = line.replace(/^[ \t]+/, "");
    return t ? ECHO_STARTS.some((s) => s.startsWith(t) || t.startsWith(s)) : false;
  }

  push(text: string): string {
    this.buf += text;
    let out = "";
    let nl: number;
    while ((nl = this.buf.indexOf("\n")) >= 0) {
      const line = this.buf.slice(0, nl);
      this.buf = this.buf.slice(nl + 1);
      if (!ECHO_LINE.test(line)) out += line + "\n";
    }
    if (!this.couldBeEcho(this.buf)) {
      out += this.buf;
      this.buf = "";
    }
    return out;
  }

  flush(): string {
    const out = ECHO_LINE.test(this.buf) ? "" : this.buf;
    this.buf = "";
    return out;
  }
}

export class TurnFilter {
  private readonly tags = new Tags();
  private readonly echo = new Echo();
  private readonly previous: string;
  private start = ""; // the turn's opening, held while it may be a planning paragraph
  private started = false;
  private repeatBuf = ""; // held while it only repeats the previous turn
  private repeating: boolean;

  constructor(previous = "") {
    this.previous = norm(previous);
    this.repeating = !!this.previous;
  }

  push(piece: string): string {
    return this.repeat(this.plan(this.echo.push(this.tags.push(piece)), false), false);
  }

  flush(): string {
    const text = this.echo.push(this.tags.flush()) + this.echo.flush();
    return this.repeat(this.plan(text, true), true);
  }

  private release(): string {
    this.started = true;
    return this.start;
  }

  private plan(text: string, end: boolean): string {
    if (this.started) return text;
    this.start += text;
    const s = this.start.replace(/^\s+/, "");
    if (!s) return end ? this.release() : "";
    if (!"**".startsWith(s.slice(0, 2))) return this.release();
    const m = PLAN_HEADING.exec(s);
    if (!m) {
      const headingOpen = !s.includes("\n") || s.endsWith("**\n");
      return end || s.length > 120 || !headingOpen ? this.release() : "";
    }
    return this.planBody(s.slice(m[0].length), end);
  }

  private planBody(body: string, end: boolean): string {
    if (body.length >= 12 && !PLAN_BODY.test(body)) return this.release();
    const gap = body.indexOf("\n\n");
    if (gap >= 0 && PLAN_BODY.test(body)) {
      this.started = true;
      return body.slice(gap).replace(/^\n+/, ""); // the planning is dropped, the answer goes on
    }
    return end || body.length > PLAN_MAX ? this.release() : "";
  }

  private repeat(text: string, end: boolean): string {
    if (!this.repeating) return text;
    this.repeatBuf += text;
    const said = norm(this.repeatBuf);
    if (said && !this.previous.startsWith(said)) {
      this.repeating = false;
      return this.repeatBuf;
    }
    if (!end) return "";
    this.repeating = false;
    return said === this.previous ? "" : this.repeatBuf;
  }
}
