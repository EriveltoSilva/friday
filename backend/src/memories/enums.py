from enum import StrEnum


class MemoryCategory(StrEnum):
    """What may be remembered. Health, family and client data are never extracted."""

    PREFERENCE = "preferencia"
    ROLE = "funcao"
    PROJECT = "projeto"
    PERSON = "pessoa"
    OTHER = "outro"


class MemoryTrust(StrEnum):
    """Where a fact came from (OpenJarvis' memory/store.py tiers). Only TRUSTED and AUTO
    reach a prompt; UNTRUSTED (and any other value) is kept for the user to review."""

    TRUSTED = "trusted"  # written or vouched for by the user
    AUTO = "auto"  # learned from the user's own words
    UNTRUSTED = "untrusted"  # learned after an email, a page or a connector, or flagged


RECALLABLE = (MemoryTrust.TRUSTED.value, MemoryTrust.AUTO.value)
