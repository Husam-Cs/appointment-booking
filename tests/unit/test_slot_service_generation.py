"""EP/BVA tests for REQ-005 generate_available_slots."""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.services.slot_service import (
    AMMAN_TZ,
    AppointmentRange,
    Exception_,
    WorkingPeriod,
    generate_available_slots,
)

MONDAY = date(2026, 1, 5)  # a Monday
MONDAY_9_11 = WorkingPeriod(day_of_week=0, start_time=time(9, 0), end_time=time(11, 0))


def test_ep_generates_consecutive_30min_slots_in_working_period():
    slots = generate_available_slots(MONDAY, 30, [MONDAY_9_11], [], [])
    assert slots == [
        (datetime(2026, 1, 5, 9, 0, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 9, 30, tzinfo=AMMAN_TZ)),
        (datetime(2026, 1, 5, 9, 30, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 10, 0, tzinfo=AMMAN_TZ)),
        (datetime(2026, 1, 5, 10, 0, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 10, 30, tzinfo=AMMAN_TZ)),
        (datetime(2026, 1, 5, 10, 30, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 11, 0, tzinfo=AMMAN_TZ)),
    ]


def test_bva_duration_that_does_not_fit_evenly_leaves_remainder_unused():
    """90-min window, 40-min slots -> only 2 slots fit (80 of 90 minutes used)."""
    period = WorkingPeriod(day_of_week=0, start_time=time(9, 0), end_time=time(10, 30))
    slots = generate_available_slots(MONDAY, 40, [period], [], [])
    assert len(slots) == 2


def test_ep_existing_appointment_removes_overlapping_slot():
    booked = AppointmentRange(
        start=datetime(2026, 1, 5, 9, 30, tzinfo=AMMAN_TZ),
        end=datetime(2026, 1, 5, 10, 0, tzinfo=AMMAN_TZ),
        status="CONFIRMED",
    )
    slots = generate_available_slots(MONDAY, 30, [MONDAY_9_11], [], [booked])
    assert (datetime(2026, 1, 5, 9, 30, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 10, 0, tzinfo=AMMAN_TZ)) not in slots
    assert len(slots) == 3


def test_ep_blocked_exception_removes_overlapping_slot():
    blocked = Exception_(date=MONDAY, start_time=time(10, 0), end_time=time(10, 30), kind="BLOCKED")
    slots = generate_available_slots(MONDAY, 30, [MONDAY_9_11], [blocked], [])
    assert (datetime(2026, 1, 5, 10, 0, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 10, 30, tzinfo=AMMAN_TZ)) not in slots
    assert len(slots) == 3


def test_ep_added_exception_creates_extra_slots_outside_working_period():
    added = Exception_(date=MONDAY, start_time=time(17, 0), end_time=time(18, 0), kind="ADDED")
    slots = generate_available_slots(MONDAY, 30, [MONDAY_9_11], [added], [])
    assert (datetime(2026, 1, 5, 17, 0, tzinfo=AMMAN_TZ), datetime(2026, 1, 5, 17, 30, tzinfo=AMMAN_TZ)) in slots
    assert len(slots) == 6  # 4 from the period + 2 from the ADDED window


def test_ep_no_working_periods_yields_no_slots():
    assert generate_available_slots(MONDAY, 30, [], [], []) == []
