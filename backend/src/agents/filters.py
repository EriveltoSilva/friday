"""What the model streams is not always meant for the user. A `TurnFilter` sits between
each model call and the browser and drops, even when split across pieces:

- reasoning that leaks into the text: `<think>…</think>`, `<thought>…</thought>`, and a
  planning paragraph under a bold "-ing" heading at the start of a turn (Gemini);
- tool calls written out as text: `[called x {…}]`, `Tool use: …`, `Tool result: …`,
  `<tool_call>…</tool_call>`, `print(default_api.x(…))` (models copy them from history);
- a later turn that only repeats the one before it (models do this after a tool).

    f = TurnFilter(previous_text)
    for piece in stream: out = f.push(piece)    # what can be shown now
    out = f.flush()                             # at the end of the turn

Text is held only while it could still become one of those; everything else passes.
"""

import re

_TAGS = [("<think>", "</think>"), ("<thought>", "</thought>"), ("<tool_call>", "</tool_call>")]
_ECHO_LINE = re.compile(
    r"^[ \t]*(\[called [\w.-]+[^\n]*\]|Tool (use|result): [^\n]*|print\(default_api\.[^\n]*\))"
    r"[ \t]*$"
)
_ECHO_STARTS = ["[called ", "Tool use: ", "Tool result: ", "print(default_api."]
_PLAN_HEADING = re.compile(r"^\*\*[A-Z][a-z]+ing\b[^*\n]{0,80}\*\*\n\n")
_PLAN_BODY = re.compile(r"^(I |I'm |My |The user|O utilizador|Vou |Estou a )")
_PLAN_MAX = 4000


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


class _Tags:
    """Drops what is inside the tags; holds a tail that could be the start of a tag."""

    def __init__(self) -> None:
        self.buf = ""
        self.inside: str | None = None  # the closing tag we wait for

    def push(self, text: str) -> str:
        self.buf += text
        out = ""
        while self.buf:
            if self.inside:
                end = self.buf.find(self.inside)
                if end < 0:
                    keep = len(self.inside) - 1
                    self.buf = self.buf[-keep:] if keep else ""
                    return out
                self.buf = self.buf[end + len(self.inside) :].lstrip("\n")
                self.inside = None
                continue
            starts = [(self.buf.find(o), o, c) for o, c in _TAGS if o in self.buf]
            if starts:
                at, _, close = min(starts)
                out += self.buf[:at]
                self.buf = self.buf[at:].split(">", 1)[1]
                self.inside = close
                continue
            prefixes = (k for o, _ in _TAGS for k in range(1, len(o)) if self.buf.endswith(o[:k]))
            hold = max(prefixes, default=0)
            out += self.buf[: len(self.buf) - hold]
            self.buf = self.buf[len(self.buf) - hold :]
            return out
        return out

    def flush(self) -> str:
        out = "" if self.inside else self.buf
        self.buf, self.inside = "", None
        return out


class _Echo:
    """Line by line: a whole line that is a tool call written out is dropped."""

    def __init__(self) -> None:
        self.buf = ""

    def _could_be_echo(self, line: str) -> bool:
        t = line.lstrip(" \t")
        return any(s.startswith(t) or t.startswith(s) for s in _ECHO_STARTS) if t else False

    def push(self, text: str) -> str:
        self.buf += text
        out = ""
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if not _ECHO_LINE.match(line):
                out += line + "\n"
        if not self._could_be_echo(self.buf):
            out, self.buf = out + self.buf, ""
        return out

    def flush(self) -> str:
        out = "" if _ECHO_LINE.match(self.buf) else self.buf
        self.buf = ""
        return out


class TurnFilter:
    def __init__(self, previous: str = "") -> None:
        self.tags, self.echo = _Tags(), _Echo()
        self.previous = _norm(previous)
        self.start = ""  # the turn's opening, held while it may be a planning paragraph
        self.started = False  # past the opening
        self.repeat = ""  # held while it only repeats the previous turn
        self.repeating = bool(self.previous)

    def _release(self) -> str:
        self.started = True
        return self.start

    def _plan(self, text: str, end: bool) -> str:
        if self.started:
            return text
        self.start += text
        s = self.start.lstrip()
        if not s:
            return self._release() if end else ""
        if not "**".startswith(s[:2]):
            return self._release()
        m = _PLAN_HEADING.match(s)
        if not m:
            heading_open = "\n" not in s or s.endswith("**\n")
            if end or len(s) > 120 or not heading_open:
                return self._release()
            return ""
        body = s[m.end() :]
        if len(body) >= 12 and not _PLAN_BODY.match(body):
            return self._release()
        gap = body.find("\n\n")
        if gap >= 0 and _PLAN_BODY.match(body):
            self.started = True
            return body[gap:].lstrip("\n")  # the planning is dropped, the answer goes on
        if end or len(body) > _PLAN_MAX:
            return self._release()
        return ""

    def _repeat(self, text: str, end: bool) -> str:
        if not self.repeating:
            return text
        self.repeat += text
        said = _norm(self.repeat)
        if said and not self.previous.startswith(said):
            self.repeating = False
            return self.repeat
        if end:
            self.repeating = False
            return "" if said == self.previous else self.repeat
        return ""

    def push(self, piece: str) -> str:
        return self._repeat(self._plan(self.echo.push(self.tags.push(piece)), False), False)

    def flush(self) -> str:
        text = self.echo.push(self.tags.flush()) + self.echo.flush()
        return self._repeat(self._plan(text, True), True)
