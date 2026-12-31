"""EP tests for REQ-003/004/010/015."""
from datetime import datetime

import pytest

from app.services.listing_service import (
    AppointmentRecord,
    ServiceListing,
    booking_history,
    clean_department,
    is_provider_profile_viewable,
    list_active_services,
    upcoming_appointments,
)

NOW = datetime(2026, 1, 5, 10, 0)


# --- REQ-003 ---

def test_ep_only_active_services_are_listed():
    services = [ServiceListing(1, True), ServiceListing(2, False), ServiceListing(3, True)]
    result = list_active_services(services)
    assert [s.id for s in result] == [1, 3]


def test_ep_no_active_services_returns_empty_list():
    assert list_active_services([ServiceListing(1, False)]) == []


# --- REQ-004 ---

def test_ep_active_provider_profile_is_viewable():
    assert is_provider_profile_viewable(True) is True


def test_ep_deactivated_provider_profile_is_not_viewable():
    assert is_provider_profile_viewable(False) is False


# --- REQ-010 ---

def test_ep_booking_history_returns_only_that_customer_most_recent_first():
    appts = [
        AppointmentRecord(1, customer_id=7, provider_id=1, start_time=datetime(2026, 1, 1), status="COMPLETED"),
        AppointmentRecord(2, customer_id=7, provider_id=1, start_time=datetime(2026, 1, 10), status="PENDING"),
        AppointmentRecord(3, customer_id=8, provider_id=1, start_time=datetime(2026, 1, 5), status="PENDING"),
    ]
    result = booking_history(appts, customer_id=7)
    assert [a.id for a in result] == [2, 1]


def test_ep_booking_history_empty_for_customer_with_no_appointments():
    assert booking_history([], customer_id=7) == []


# --- REQ-015 ---

def test_ep_upcoming_appointments_filters_future_active_for_that_provider():
    appts = [
        AppointmentRecord(1, customer_id=1, provider_id=5, start_time=datetime(2026, 1, 10), status="PENDING"),
        AppointmentRecord(2, customer_id=1, provider_id=5, start_time=datetime(2026, 1, 1), status="PENDING"),  # past
        AppointmentRecord(3, customer_id=1, provider_id=6, start_time=datetime(2026, 1, 10), status="PENDING"),  # other provider
        AppointmentRecord(4, customer_id=1, provider_id=5, start_time=datetime(2026, 1, 12), status="CANCELLED"),  # inactive
    ]
    result = upcoming_appointments(appts, provider_id=5, now=NOW)
    assert [a.id for a in result] == [1]


@pytest.mark.parametrize("name, expected", [("Dental", "Dental"), ("dental", "Other"), ("", "Other")])
def test_clean_department(name, expected):
    assert clean_department(name) == expected
