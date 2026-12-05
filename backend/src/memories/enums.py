from enum import StrEnum


class MemoryCategory(StrEnum):
    """What may be remembered. Health, family and client data are never extracted."""

    PREFERENCE = "preferencia"
    ROLE = "funcao"
    PROJECT = "projeto"
    PERSON = "pessoa"
    OTHER = "outro"
