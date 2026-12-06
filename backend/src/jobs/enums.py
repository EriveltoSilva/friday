from enum import StrEnum


class JobKind(StrEnum):
    AGENT = "agent"  # start a background agent
    RESUME = "resume"  # a background agent carries on after the user's yes or no
    CONNECTOR = "connector"  # read one source of a connected account (src/connectors/sync.py)


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class AgentStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"  # an action waits for the user's yes
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"


ACTIVE = (AgentStatus.QUEUED, AgentStatus.RUNNING, AgentStatus.WAITING)
