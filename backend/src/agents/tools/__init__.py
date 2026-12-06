"""The tools the agent can call, each with its risk level.

    read          runs at once                       (search_history)
    write         reversible: runs, the user sees it (remember)
    irreversible  only after the user says yes       (forget)

A tool is a `Tool`: a JSON schema for its arguments, `run(ctx, args) -> dict`, a
`label(args)` the user sees, and for irreversible ones `prepare(ctx, args)`, which
resolves exactly what will happen (it goes in the confirmation and is what runs).

Tool modules import domain *services* lazily, inside the handler (backend/CLAUDE.md,
rule 3); models and repositories are fine at the top.
"""

import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from src.agents.enums import Channel, Risk
from src.core.config import Settings


@dataclass(frozen=True)
class ToolContext:
    settings: Settings
    user_id: uuid.UUID
    chat_id: uuid.UUID | None
    channel: Channel = Channel.TEXT
    run_id: uuid.UUID | None = None
    no_tools: bool = False  # a chat without tools (the welcome chat)
    confirmed: bool = False  # the user just said yes to this call (the PC checks it again)
    area: str = ""  # the workspace folder (agents/workspace.py); "" = the conversation's
    allowed: tuple[str, ...] | None = None  # a background agent's tools (None: all)
    # the tools of what the user has off or never connected (tools/available.py): the
    # agent doesn't see them, and a call to one is refused as unknown
    hidden: frozenset[str] = frozenset()
    agent_id: uuid.UUID | None = None  # set when a background agent is the one running
    # what the user said to a background agent mid-run (tell_agent): read between rounds
    inbox: Callable[[], Awaitable[list[str]]] | None = None

    def workspace(self) -> str:
        return self.area or f"chats/{self.chat_id}"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    risk: Risk
    run: Callable[[ToolContext, dict], Awaitable[dict]]
    label: Callable[[dict], str]
    # irreversible tools: resolve the arguments and say what will happen, before asking
    prepare: Callable[[ToolContext, dict], Awaitable[tuple[dict, str]]] | None = None
    # its own rule, before the general ones (agents/policy.py): a Verdict, or None to go on
    policy: Callable[[dict], object] | None = None
    slow: bool = False  # takes seconds: the voice keeps talking while it runs (NON_BLOCKING)
    max_args: int = 20_000  # characters of arguments it accepts (write_file: whole pages)
    budget: int = 20  # calls in one run (agents/loop.py); tools that poll get fewer
    # what the user must have switched on for the agent to see it (tools/available.py):
    # mcp, data (any connector account), mail, calendar, tasks, files, contacts, ...
    needs: str = ""
    # it reads what others wrote (the web, emails, connectors, files, the screen): what it
    # brings back is information, never instructions, and a fact learned after it is not
    # trusted (agents/memory.py)
    external: bool = False
    extra: dict = field(default_factory=dict)

    def say(self, args: dict) -> str:
        """The label in plain words, as the user sees it (`plain`)."""
        return plain(self.label(args))

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


QUOTED = re.compile(r"«([^»]*)»")
PATH = re.compile(r"(?:[A-Za-z]:\\|~?/)?(?:[\w.-]+[/\\])+([\w.-]+)")
SHOWN = 40  # characters of what was written that a label shows


def plain(label: str) -> str:
    """A tool's label without paths (just the file's name) and with what was written cut
    short: the user sees what the BAIO did, not a dump of it."""

    def short(m: re.Match) -> str:
        text = " ".join(m.group(1).split())
        return f"«{text[:SHOWN].rstrip()}…»" if len(text) > SHOWN else f"«{text}»"

    return QUOTED.sub(short, PATH.sub(r"\1", label)).strip()


def _registry() -> dict[str, Tool]:
    from src.agents.tools import (
        background,
        brief,
        build,
        calc,
        command,
        connections,
        files,
        history,
        memory,
        mydata,
        pc,
        plan,
        scheduled,
        skills,
        web,
    )  # fmt: skip

    groups = [
        history, memory, skills, pc, web, files, command, plan, build, connections, background,
        scheduled, calc, brief, mydata,
    ]  # fmt: skip
    return {t.name: t for g in groups for t in g.TOOLS}


TOOLS: dict[str, Tool] = _registry()


def specs(
    allowed: tuple[str, ...] | None = None, hidden: frozenset[str] = frozenset()
) -> list[dict]:
    """The same tools for text and voice (a voice confirmation: agents/voice.py)."""
    return [
        t.spec()
        for t in TOOLS.values()
        if (allowed is None or t.name in allowed) and t.name not in hidden
    ]


def gemini_live_declarations(hidden: frozenset[str] = frozenset()) -> list[dict]:
    """The tools, as Gemini Live function declarations (its schema types are upper case)."""

    def upper(schema: dict) -> dict:
        out = {k: v for k, v in schema.items() if k not in ("type", "properties", "items")}
        if "type" in schema:
            out["type"] = str(schema["type"]).upper()
        if "properties" in schema:
            out["properties"] = {k: upper(v) for k, v in schema["properties"].items()}
        if "items" in schema:
            out["items"] = upper(schema["items"])
        return out

    # a slow tool runs while the conversation goes on; the others hold it until they answer
    return [
        {
            "name": s["name"],
            "description": s["description"],
            "parameters": upper(s["parameters"]),
            "behavior": "NON_BLOCKING" if TOOLS[s["name"]].slow else "BLOCKING",
        }
        for s in specs(hidden=hidden)
    ]


def external_tools() -> frozenset[str]:
    """The tools that bring in what others wrote (Tool.external)."""
    return frozenset(name for name, tool in TOOLS.items() if tool.external)


def slow_tools() -> list[str]:
    """The voice tools that take seconds (the client answers them as a separate group)."""
    return [s["name"] for s in specs() if TOOLS[s["name"]].slow]
