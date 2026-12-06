"""Every model, imported once so Base.metadata knows them all (Alembic, seeds).

A new model is not seen by `alembic revision --autogenerate` until it is imported here.
"""

from src.agents.models import AgentRun, Persona, ProviderLimit, ToolCall
from src.chats.models import Chat, Message
from src.devices.models import Device, DevicePairing
from src.identity.models import User, UserSettings
from src.memories.models import UserMemory
from src.projects.models import Project
from src.skills.models import Skill, SkillProposal, SkillUsage, SkillVersion

__all__ = [
    "AgentRun",
    "Chat",
    "Device",
    "DevicePairing",
    "Message",
    "Persona",
    "Project",
    "ProviderLimit",
    "Skill",
    "SkillProposal",
    "SkillUsage",
    "SkillVersion",
    "ToolCall",
    "User",
    "UserMemory",
    "UserSettings",
]
