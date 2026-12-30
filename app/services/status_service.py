"""Appointment status transitions (BR-008)."""
from enum import Enum


class Status(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


# Only these transitions are valid. PENDING -> CONFIRMED is always an
# explicit provider action; it is never entered automatically anywhere
# in the system (Phase 1 correction, see doc Section 4/7).
ALLOWED_TRANSITIONS = {
    Status.PENDING: {Status.CONFIRMED, Status.CANCELLED},
    Status.CONFIRMED: {Status.COMPLETED, Status.CANCELLED, Status.NO_SHOW},
    Status.COMPLETED: set(),
    Status.CANCELLED: set(),
    Status.NO_SHOW: set(),
}


def transition_status(current: Status, new_status: Status) -> Status:
    """Return `new_status` if the transition is valid; raise otherwise."""
    if new_status not in ALLOWED_TRANSITIONS.get(current, set()):
        raise ValueError(f"Invalid transition: {current} -> {new_status}")
    return new_status
