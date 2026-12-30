"""EP tests for BR-001, BR-002, BR-011, BR-012, BR-013."""
from datetime import date, datetime, time

from app.services.slot_service import (
    AppointmentRange,
    Exception_,
    WorkingPeriod,
    exception_conflicts_with_appointments,
    is_slot_available,
    is_valid_period,
    period_overlaps_existing,
)

MONDAY_9_12 = WorkingPeriod(day_of_week=0, start_time=time(9, 0), end_time=time(12, 0))


# --- BR-012: period validity (start < end, same day) ---

def test_ep_valid_period_start_before_end():
    assert is_valid_period(time(9, 0), time(12, 0)) is True


def test_ep_invalid_period_start_after_end():
    assert is_valid_period(time(12, 0), time(9, 0)) is False


def test_ep_invalid_period_start_equals_end():
    assert is_valid_period(time(9, 0), time(9, 0)) is False


# --- BR-011: multiple non-overlapping periods per day ---

def test_ep_second_non_overlapping_period_same_day_is_allowed():
    assert period_overlaps_existing(time(14, 0), time(17, 0), [MONDAY_9_12]) is False


def test_ep_overlapping_period_same_day_is_rejected():
    assert period_overlaps_existing(time(11, 0), time(13, 0), [MONDAY_9_12]) is True


# --- BR-001/BR-002: is_slot_available ---

def test_ep_slot_available_within_hours_no_conflicts():
    start = datetime(2026, 1, 5, 9, 30)  # a Monday
    end = datetime(2026, 1, 5, 10, 0)
    assert is_slot_available(start, end, [MONDAY_9_12], [], []) is True


def test_ep_slot_rejected_outside_working_hours():
    start = datetime(2026, 1, 5, 13, 0)
    end = datetime(2026, 1, 5, 13, 30)
    assert is_slot_available(start, end, [MONDAY_9_12], [], []) is False


def test_ep_slot_rejected_blocked_by_exception():
    start = datetime(2026, 1, 5, 10, 0)
    end = datetime(2026, 1, 5, 10, 30)
    blocked = Exception_(date=date(2026, 1, 5), start_time=time(10, 0), end_time=time(11, 0), kind="BLOCKED")
    assert is_slot_available(start, end, [MONDAY_9_12], [blocked], []) is False


def test_ep_slot_rejected_overlapping_existing_appointment():
    start = datetime(2026, 1, 5, 9, 30)
    end = datetime(2026, 1, 5, 10, 0)
    existing = AppointmentRange(
        start=datetime(2026, 1, 5, 9, 45), end=datetime(2026, 1, 5, 10, 15), status="CONFIRMED"
    )
    assert is_slot_available(start, end, [MONDAY_9_12], [], [existing]) is False


def test_ep_slot_available_despite_cancelled_overlap():
    """A CANCELLED appointment does not block the slot (only active ones do)."""
    start = datetime(2026, 1, 5, 9, 30)
    end = datetime(2026, 1, 5, 10, 0)
    cancelled = AppointmentRange(
        start=datetime(2026, 1, 5, 9, 45), end=datetime(2026, 1, 5, 10, 15), status="CANCELLED"
    )
    assert is_slot_available(start, end, [MONDAY_9_12], [], [cancelled]) is True


# --- BR-013: BLOCKED exception vs. existing appointments ---

def test_ep_blocking_free_range_is_allowed():
    assert exception_conflicts_with_appointments(
        datetime(2026, 1, 5, 13, 0), datetime(2026, 1, 5, 14, 0), []
    ) is False


def test_ep_blocking_range_with_active_appointment_is_rejected():
    existing = AppointmentRange(
        start=datetime(2026, 1, 5, 13, 30), end=datetime(2026, 1, 5, 14, 0), status="PENDING"
    )
    assert exception_conflicts_with_appointments(
        datetime(2026, 1, 5, 13, 0), datetime(2026, 1, 5, 14, 0), [existing]
    ) is True
