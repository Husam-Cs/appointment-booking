"""EP/BVA tests for BR-005/BR-006 (shared Cancel/Reschedule precondition)."""
from datetime import datetime

from app.services.lifecycle_service import validate_modifiable

NOW = datetime(2026, 1, 5, 10, 0)
FUTURE = datetime(2026, 1, 5, 12, 0)
PAST = datetime(2026, 1, 5, 8, 0)


def test_ep_pending_future_is_modifiable():
    assert validate_modifiable("PENDING", FUTURE, NOW) is True


def test_ep_confirmed_future_is_modifiable():
    assert validate_modifiable("CONFIRMED", FUTURE, NOW) is True


def test_ep_completed_is_never_modifiable():
    assert validate_modifiable("COMPLETED", FUTURE, NOW) is False


def test_ep_cancelled_is_never_modifiable():
    assert validate_modifiable("CANCELLED", FUTURE, NOW) is False


def test_bva_past_appointment_is_immutable():
    """BR-006: a past appointment can't be modified even if its status
    would otherwise allow it."""
    assert validate_modifiable("PENDING", PAST, NOW) is False


def test_bva_start_time_equal_to_now_is_not_future():
    assert validate_modifiable("PENDING", NOW, NOW) is False
