"""EP + 2-value BVA for BR-004 (2-hour cancellation/reschedule deadline,
exact boundary denied)."""
from datetime import datetime, timedelta

from app.services.cancellation_service import check_cancellation_window

NOW = datetime(2026, 1, 1, 12, 0, 0)


# --- Equivalence Partitioning ---
# BR-004 collapses "exactly 2h" and "<2h" into one denied class; the BVA
# pair below is what actually distinguishes the boundary.

def test_ep_allowed_well_above_two_hours():
    start = NOW + timedelta(hours=5)
    assert check_cancellation_window(start, NOW) is True


def test_ep_denied_well_below_two_hours():
    start = NOW + timedelta(minutes=30)
    assert check_cancellation_window(start, NOW) is False


# --- 2-value Boundary Value Analysis on the 2-hour boundary ---

def test_bva_just_above_boundary_2h1m_is_allowed():
    start = NOW + timedelta(hours=2, minutes=1)
    assert check_cancellation_window(start, NOW) is True


def test_bva_exactly_at_boundary_2h0m_is_denied():
    start = NOW + timedelta(hours=2)
    assert check_cancellation_window(start, NOW) is False


def test_bva_just_below_boundary_1h59m_is_denied():
    start = NOW + timedelta(hours=1, minutes=59)
    assert check_cancellation_window(start, NOW) is False
