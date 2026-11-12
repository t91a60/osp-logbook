"""Trip lifecycle shared by application and persistence layers."""

from enum import StrEnum


class TripStatus(StrEnum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
