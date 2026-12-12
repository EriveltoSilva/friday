/**
 * What gets said out loud from a text answer, a sentence at a time while it streams in,
 * so the voice can start before the answer is finished (the classic voice).
 *
 *   const said = new SpeechText((sentence) => queue.push(sentence));
 *   said.push(delta) ... said.flush()
 *
 * Prose is said. What is for the screen stays there: list items, headings, quotes,
 * tables, code blocks and the "Fontes:" line. Markdown, links, bare URLs, file paths,
 * long inline code and emoji are dropped from what is said. The first piece is cut
 * early (at a comma past EARLY characters) so the first word comes sooner; a sentence
 * that runs on is said in pieces of about LONG characters.
 */

const SENTENCE_END = /[.!?…]+["'”’»)\]]*(?=\s)/g;
const SCREEN_ONLY = /^\s*(?:[-*•+]\s|\d{1,2}[.)]\s|>|#{1,6}\s|\||(?:fontes?|sources?)\s*:)/i;
const LONG = 220;
const EARLY = 30;

/** A piece of markdown as it is said: "" when nothing in it is worth saying. */
export function speakable(text: string): string {
  const s = text
    .replace(/\[([^\]]*)\]\((?:https?:|mailto:)[^)]*\)/g, "$1") // [name](url) -> name
    .replace(/<?\b(?:https?:\/\/|www\.)\S+/gi, (u) => u.match(/[.,!?;:]*$/)![0]) // bare URLs (the full stop stays)
    .replace(/`([^`]*)`/g, (_, c: string) => (c.length > 24 || /[/\\{}();=<>]/.test(c) ? "" : c)) // code: short words only
    .replace(/(\*\*|__|\*|_|~~)(?=\S)([^*_~]*?\S)\1/g, "$2") // bold, italic, struck
    .replace(/(?:^|\s)(?:[A-Za-z]:\\|~?\/)?(?:[\w.-]+[/\\]){2,}[\w.-]*/g, " ") // file paths
    .replace(/[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/gu, "")
    .replace(/\(\s*\)|\[\s*\]/g, "")
    .replace(/\s+([,.!?;:])/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  return /[\p{L}\p{N}]/u.test(s) ? s : "";
}

export class SpeechText {
  private buf = "";
  private atLineStart = true;
  private fence = false;
  private skip = false; // inside a line that is for the screen only
  private said = 0; // pieces emitted
  private readonly emit: (sentence: string) => void;

  constructor(emit: (sentence: string) => void) {
    this.emit = emit;
  }

  push(text: string): void {
    this.buf += text;
    this.drain(false);
  }

  /** The answer ended: say what is left, even without a full stop. */
  flush(): void {
    this.drain(true);
  }

  private out(piece: string): void {
    const s = speakable(piece);
    if (!s) return;
    this.said++;
    this.emit(s);
  }

  private drain(all: boolean): void {
    for (;;) {
      if (!this.buf) return;
      if (this.atLineStart) {
        const nl = this.buf.indexOf("\n");
        const head = (nl < 0 ? this.buf : this.buf.slice(0, nl)).trimStart();
        // too little of the line to know what kind it is ("1", "Fon"): wait for more
        const maybeSources = !!head && "fontes:".startsWith(head.toLowerCase().trimEnd());
        if (nl < 0 && !all && (maybeSources || (head.length < 4 && !/\p{L}{3}/u.test(head)))) return;
        this.atLineStart = false;
        if (/^(```|~~~)/.test(head)) {
          this.fence = !this.fence;
          this.skip = true;
        } else this.skip = this.fence || SCREEN_ONLY.test(head);
      }
      const nl = this.buf.indexOf("\n");
      if (this.skip) {
        if (nl < 0) {
          if (all) this.buf = "";
          return;
        }
        this.buf = this.buf.slice(nl + 1);
        this.atLineStart = true;
        this.skip = false;
        continue;
      }
      if (nl === 0) {
        this.buf = this.buf.slice(1);
        this.atLineStart = true;
        continue;
      }
      const line = nl < 0 ? this.buf : this.buf.slice(0, nl);
      let cut = this.said ? -1 : this.early(line);
      if (cut < 0) {
        SENTENCE_END.lastIndex = 0;
        for (let m; (m = SENTENCE_END.exec(line)); ) {
          cut = m.index + m[0].length;
          break;
        }
      }
      if (cut < 0 && nl >= 0) cut = nl;
      if (cut < 0 && line.length > LONG) {
        const comma = line.lastIndexOf(", ", LONG);
        cut = comma > 40 ? comma + 1 : line.lastIndexOf(" ", LONG);
      }
      if (cut <= 0) {
        if (!all) return;
        cut = line.length;
      }
      this.out(line.slice(0, cut));
      this.buf = this.buf.slice(cut).replace(/^[ \t]+/, "");
      if (this.buf.startsWith("\n")) {
        this.buf = this.buf.slice(1);
        this.atLineStart = true;
      }
    }
  }

  /** The first piece: up to a comma or a sentence end past EARLY characters, else -1. */
  private early(line: string): number {
    for (const m of line.matchAll(/[,;:](?=\s)|[.!?…](?=\s)/g)) {
      if (m.index! + 1 >= EARLY) return m.index! + 1;
    }
    return -1;
  }
}
