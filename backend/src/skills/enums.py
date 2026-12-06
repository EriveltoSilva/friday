from enum import StrEnum


class SkillScope(StrEnum):
    PERSONAL = "personal"  # one user's
    ORG = "org"  # everyone's: approved and signed by an administrator


class SkillStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class SkillOrigin(StrEnum):
    LEARNED = "learned"  # proposed by the agent after a request, approved by the user
    MANUAL = "manual"  # the user asked to save it, or wrote it
    PROMOTED = "promoted"  # a personal one an administrator made the organisation's
    INSTALLED = "installed"  # from a link (GitHub, skills.sh)
    CATALOG = "catalog"  # ready-made, shipped with the BAIO (skills/catalog.py)


class ProposalKind(StrEnum):
    NEW = "new"  # a new procedure learned
    UPDATE = "update"  # a better version of one the user has
    ORG = "org"  # a personal one proposed to the organisation (administrators decide)


class ProposalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
