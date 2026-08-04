from enum import StrEnum


class Role(StrEnum):
    DOC = "doc"
    NURSE = "nurse"
    ADMIN = "admin"


DISPENSE_ROLES = frozenset({Role.NURSE, Role.ADMIN})