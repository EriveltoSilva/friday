from enum import StrEnum


class RunStatus(StrEnum):
    RUNNING = "running"
    WAITING = "waiting"  # paused: an irreversible tool waits for the user's yes or no
    DONE = "done"
    CANCELLED = "cancelled"
    FAILED = "failed"


class Risk(StrEnum):
    READ = "read"  # runs at once
    WRITE = "write"  # reversible: runs, and the user sees it
    IRREVERSIBLE = "irreversible"  # only after the user explicitly confirms


class ToolCallStatus(StrEnum):
    PENDING = "pending"  # waiting for confirmation
    DONE = "done"
    ERROR = "error"
    REFUSED = "refused"  # the user said no, or the tool isn't allowed here
    CANCELLED = "cancelled"


class Channel(StrEnum):
    TEXT = "text"
    VOICE = "voice"
