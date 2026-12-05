from enum import StrEnum


class UserRole(StrEnum):
    USER = "user"
    ADMIN = "admin"  # manages the persona, skills, integrations and devices
    AUDITOR = "auditor"  # reads the audit log, changes nothing
