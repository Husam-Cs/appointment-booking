"""EP tests for BR-009 (service deactivation guard)."""
from datetime import datetime

from app.services.catalog_service import can_deactivate_service, is_valid_service_definition
from app.services.slot_service import AppointmentRange


def test_ep_deactivation_allowed_with_no_appointments():
    assert can_deactivate_service([]) is True


def test_ep_deactivation_allowed_when_only_cancelled_appointments():
    appts = [
        AppointmentRange(
            start=datetime(2026, 1, 5, 9, 0), end=datetime(2026, 1, 5, 9, 30), status="CANCELLED"
        )
    ]
    assert can_deactivate_service(appts) is True


def test_ep_deactivation_rejected_with_active_pending_appointment():
    appts = [
        AppointmentRange(
            start=datetime(2026, 1, 5, 9, 0), end=datetime(2026, 1, 5, 9, 30), status="PENDING"
        )
    ]
    assert can_deactivate_service(appts) is False


def test_ep_deactivation_rejected_with_active_confirmed_appointment():
    appts = [
        AppointmentRange(
            start=datetime(2026, 1, 5, 9, 0), end=datetime(2026, 1, 5, 9, 30), status="CONFIRMED"
        )
    ]
    assert can_deactivate_service(appts) is False


# --- REQ-012: service definition validity ---

def test_ep_valid_service_definition_accepted():
    assert is_valid_service_definition("Haircut", 30) is True


def test_ep_blank_name_rejected():
    assert is_valid_service_definition("   ", 30) is False


def test_bva_zero_duration_rejected():
    assert is_valid_service_definition("Haircut", 0) is False


def test_bva_negative_duration_rejected():
    assert is_valid_service_definition("Haircut", -5) is False
