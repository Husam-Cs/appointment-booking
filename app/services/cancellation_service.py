"""Cancellation/reschedule deadline validation (BR-004, approved: 2 hours,
exact-boundary denied)."""
from datetime import datetime, timedelta

CANCELLATION_WINDOW = timedelta(hours=2)


def check_cancellation_window(appointment_start: datetime, now: datetime) -> bool:
    """Return True only if more than CANCELLATION_WINDOW remains before start.

    Strictly-greater-than semantics per BR-004: at exactly 2 hours remaining,
    this returns False (denied). This is the regression test target called
    out in the Phase 1 doc's white-box section.
    """
    return (appointment_start - now) > CANCELLATION_WINDOW
