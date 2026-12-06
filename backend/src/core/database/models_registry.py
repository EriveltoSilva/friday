"""Every model, imported once so Base.metadata knows them all (Alembic, seeds).

A new model is not seen by `alembic revision --autogenerate` until it is imported here.
"""

from src.agents.models import (
    AgentRun,
    AuditEntry,
    ModelUsage,
    Persona,
    ProviderLimit,
    ToolCall,
    ToolLimit,
)
from src.brief.models import DailyBrief, Reminder
from src.chats.channels.models import ChannelIdentity, ChannelPairing
from src.chats.models import Chat, Message
from src.connections.models import McpConnection
from src.connectors.models import ConnectorAccount, ConnectorChunk, ConnectorItem, ConnectorSync
from src.devices.models import Device, DeviceMessage, DevicePairing
from src.identity.models import User, UserSettings
from src.jobs.models import BackgroundAgent, Job, Notification, ScheduledJob
from src.memories.models import UserMemory
from src.projects.models import Project
from src.skills.models import Skill, SkillProposal, SkillUsage, SkillVersion

__all__ = [
    "AgentRun",
    "AuditEntry",
    "BackgroundAgent",
    "ChannelIdentity",
    "ChannelPairing",
    "Chat",
    "ConnectorAccount",
    "ConnectorChunk",
    "ConnectorItem",
    "ConnectorSync",
    "DailyBrief",
    "Device",
    "DeviceMessage",
    "DevicePairing",
    "Job",
    "McpConnection",
    "Message",
    "ModelUsage",
    "Notification",
    "Persona",
    "Project",
    "ProviderLimit",
    "Reminder",
    "ScheduledJob",
    "Skill",
    "SkillProposal",
    "SkillUsage",
    "SkillVersion",
    "ToolCall",
    "ToolLimit",
    "User",
    "UserMemory",
    "UserSettings",
]
