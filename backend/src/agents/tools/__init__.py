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
    voice: bool = True  # offered in voice conversations (never the irreversible ones)
    extra: dict = field(default_factory=dict)

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


def _registry() -> dict[str, Tool]:
    from src.agents.tools import history, memory

    return {t.name: t for t in [*history.TOOLS, *memory.TOOLS]}


TOOLS: dict[str, Tool] = _registry()


def specs(channel: Channel = Channel.TEXT) -> list[dict]:
    return [
        t.spec()
        for t in TOOLS.values()
        if channel == Channel.TEXT or (t.voice and t.risk != Risk.IRREVERSIBLE)
    ]


def gemini_live_declarations() -> list[dict]:
    """The voice tools, as Gemini Live function declarations (its schema types are upper case)."""

    def upper(schema: dict) -> dict:
        out = {k: v for k, v in schema.items() if k not in ("type", "properties", "items")}
        if "type" in schema:
            out["type"] = str(schema["type"]).upper()
        if "properties" in schema:
            out["properties"] = {k: upper(v) for k, v in schema["properties"].items()}
        if "items" in schema:
            out["items"] = upper(schema["items"])
        return out

    return [
        {"name": s["name"], "description": s["description"], "parameters": upper(s["parameters"])}
        for s in specs(Channel.VOICE)
    ]
