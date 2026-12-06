"""What the agent may see of what each user switched on (O meu agente): a tool that
needs something the user has off, or never connected, is left out of the list the model
gets, and a call to it is refused as unknown. The agent can't switch anything on or off.

    hidden(user_id) -> frozenset of tool names
"""

import uuid

from src.agents.tools import TOOLS
from src.core.database import get_sessionmaker


async def switched_on(user_id: uuid.UUID) -> set[str]:
    """mcp (an MCP connection on), data (a connector account on) and its sources."""
    from src.connections.repositories import ConnectionRepository  # lazily: rule 3
    from src.connectors.repositories import AccountRepository

    async with get_sessionmaker()() as db:
        on = await AccountRepository(db).sources_on(user_id)
        if on:
            on.add("data")
        if any(c.enabled for c in await ConnectionRepository(db).mine(user_id)):
            on.add("mcp")
    return on


async def hidden(user_id: uuid.UUID) -> frozenset[str]:
    on = await switched_on(user_id)
    return frozenset(t.name for t in TOOLS.values() if t.needs and t.needs not in on)
