"""Shared precondition for Cancel (REQ-008) and Reschedule (REQ-009):
BR-005 (only PENDING/CONFIRMED, future-only) + BR-006 (past is immutable).
One function so both use cases share the same validated branches."""
from datetime import datetime

MODIFIABLE_STATUSES = {"PENDING", "CONFIRMED"}


def validate_modifiable(status: str, start_time: datetime, now: datetime) -> bool:
    """True only if the appointment may still be cancelled or rescheduled."""
    if status not in MODIFIABLE_STATUSES:
        return False
    return start_time > now
