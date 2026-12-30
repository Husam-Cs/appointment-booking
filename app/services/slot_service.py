"""Slot availability logic (BR-001, BR-002, BR-011, BR-012, BR-013).

Pure functions: callers (the future repository layer) fetch working
periods / exceptions / existing appointments from the DB and pass them
in as plain data, so none of this needs a live database to test.
"""
from dataclasses import dataclass
from datetime import date, time, datetime, timedelta
from zoneinfo import ZoneInfo

AMMAN_TZ = ZoneInfo("Asia/Amman")  # BR-014: one system-wide timezone


@dataclass(frozen=True)
class WorkingPeriod:
    day_of_week: int  # 0=Monday .. 6=Sunday
    start_time: time
    end_time: time


@dataclass(frozen=True)
class Exception_:  # noqa: N801 - "Exception" alone would shadow the builtin
    date: date
    start_time: time
    end_time: time
    kind: str  # "BLOCKED" or "ADDED"


@dataclass(frozen=True)
class AppointmentRange:
    start: datetime
    end: datetime
    status: str  # only PENDING/CONFIRMED are "active" for conflict purposes


ACTIVE_STATUSES = {"PENDING", "CONFIRMED"}


def _ranges_overlap(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end


# --- BR-011 / BR-012: working period validation ---

def is_valid_period(start_time: time, end_time: time) -> bool:
    """BR-012: a period must start before it ends, within the same day
    (no overnight periods in Phase 1)."""
    return start_time < end_time


def period_overlaps_existing(
    new_start: time, new_end: time, existing_periods_same_day: list[WorkingPeriod]
) -> bool:
    """BR-011: a new period must not overlap any existing period for that
    provider on the same day."""
    return any(
        _ranges_overlap(new_start, new_end, p.start_time, p.end_time)
        for p in existing_periods_same_day
    )


# --- BR-013: BLOCKED exception vs. existing appointments ---

def exception_conflicts_with_appointments(
    exception_start: datetime, exception_end: datetime, existing_appointments: list[AppointmentRange]
) -> bool:
    """True if a BLOCKED exception would overlap an active appointment,
    in which case BR-013 requires rejecting it."""
    return any(
        _ranges_overlap(exception_start, exception_end, appt.start, appt.end)
        for appt in existing_appointments
        if appt.status in ACTIVE_STATUSES
    )


# --- BR-001 / BR-002: overall slot availability ---

def is_within_a_working_period(
    start: datetime, end: datetime, periods_for_day: list[WorkingPeriod]
) -> bool:
    return any(
        p.start_time <= start.time() and end.time() <= p.end_time
        for p in periods_for_day
    )


def is_blocked_by_exception(start: datetime, end: datetime, exceptions_for_day: list[Exception_]) -> bool:
    return any(
        ex.kind == "BLOCKED" and _ranges_overlap(start.time(), end.time(), ex.start_time, ex.end_time)
        for ex in exceptions_for_day
    )


def overlaps_existing_appointment(
    start: datetime, end: datetime, existing_appointments: list[AppointmentRange]
) -> bool:
    return any(
        appt.status in ACTIVE_STATUSES and _ranges_overlap(start, end, appt.start, appt.end)
        for appt in existing_appointments
    )


def is_slot_available(
    start: datetime,
    end: datetime,
    periods_for_day: list[WorkingPeriod],
    exceptions_for_day: list[Exception_],
    existing_appointments: list[AppointmentRange],
) -> bool:
    """BR-001: within working hours, not BLOCKED, and not overlapping an
    existing active appointment."""
    if not is_within_a_working_period(start, end, periods_for_day):
        return False
    if is_blocked_by_exception(start, end, exceptions_for_day):
        return False
    if overlaps_existing_appointment(start, end, existing_appointments):
        return False
    return True


def generate_available_slots(
    target_date: date,
    duration_minutes: int,
    periods_for_day: list[WorkingPeriod],
    exceptions_for_day: list[Exception_],
    existing_appointments: list[AppointmentRange],
) -> list[tuple[datetime, datetime]]:
    """REQ-005: candidate (start, end) slots on target_date, stepped by
    duration_minutes, in Asia/Amman (BR-014). Candidate windows are the
    provider's working periods plus any ADDED exception ranges; each
    candidate is then filtered through is_slot_available so BLOCKED
    exceptions and existing appointments are honored the same way
    everywhere (no separate availability rule duplicated here)."""
    duration = timedelta(minutes=duration_minutes)
    added_as_periods = [
        WorkingPeriod(
            day_of_week=target_date.weekday(), start_time=ex.start_time, end_time=ex.end_time
        )
        for ex in exceptions_for_day
        if ex.kind == "ADDED"
    ]
    windows = periods_for_day + added_as_periods

    candidates: list[tuple[datetime, datetime]] = []
    for window in windows:
        cursor = datetime.combine(target_date, window.start_time, tzinfo=AMMAN_TZ)
        window_end = datetime.combine(target_date, window.end_time, tzinfo=AMMAN_TZ)
        while cursor + duration <= window_end:
            candidates.append((cursor, cursor + duration))
            cursor += duration

    return [
        (start, end)
        for start, end in candidates
        if is_slot_available(start, end, windows, exceptions_for_day, existing_appointments)
    ]
