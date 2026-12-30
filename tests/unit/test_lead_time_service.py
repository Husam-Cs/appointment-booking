"""EP + 2-value BVA for BR-003 (30-minute minimum lead time)."""
from datetime import datetime, timedelta

from app.services.lead_time_service import check_lead_time

NOW = datetime(2026, 1, 1, 12, 0, 0)


# --- Equivalence Partitioning ---

def test_ep_valid_lead_time_well_above_minimum():
    start = NOW + timedelta(hours=2)
    assert check_lead_time(start, NOW) is True


def test_ep_invalid_lead_time_well_below_minimum():
    start = NOW + timedelta(minutes=5)
    assert check_lead_time(start, NOW) is False


def test_ep_invalid_start_time_in_the_past():
    start = NOW - timedelta(minutes=10)
    assert check_lead_time(start, NOW) is False


# --- 2-value Boundary Value Analysis on the 30-minute boundary ---

def test_bva_just_below_boundary_29m59s_is_invalid():
    start = NOW + timedelta(minutes=29, seconds=59)
    assert check_lead_time(start, NOW) is False


def test_bva_exactly_at_boundary_30m0s_is_valid():
    start = NOW + timedelta(minutes=30)
    assert check_lead_time(start, NOW) is True
