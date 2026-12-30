"""EP tests for BR-007 (ownership/role view and modify checks)."""
import pytest

from app.services.authorization_service import (
    Appointment,
    User,
    can_modify_appointment,
    can_view_appointment,
)

CUSTOMER = User(id=1, role="CUSTOMER")
OTHER_CUSTOMER = User(id=2, role="CUSTOMER")
PROVIDER = User(id=10, role="PROVIDER")
OTHER_PROVIDER = User(id=11, role="PROVIDER")
ADMIN = User(id=99, role="ADMIN")

APPT = Appointment(id=500, customer_id=1, provider_id=10)


# --- can_view_appointment ---

def test_ep_admin_can_view_any_appointment():
    assert can_view_appointment(ADMIN, APPT) is True


def test_ep_owning_customer_can_view():
    assert can_view_appointment(CUSTOMER, APPT) is True


def test_ep_owning_provider_can_view():
    assert can_view_appointment(PROVIDER, APPT) is True


def test_ep_non_owning_customer_cannot_view():
    assert can_view_appointment(OTHER_CUSTOMER, APPT) is False


def test_ep_non_owning_provider_cannot_view():
    assert can_view_appointment(OTHER_PROVIDER, APPT) is False


def test_ep_unknown_role_cannot_view():
    stranger = User(id=1, role="GUEST")
    assert can_view_appointment(stranger, APPT) is False


# --- can_modify_appointment ---

def test_ep_owning_customer_can_modify():
    assert can_modify_appointment(CUSTOMER, APPT) is True


def test_ep_owning_provider_can_modify():
    assert can_modify_appointment(PROVIDER, APPT) is True


def test_ep_non_owning_customer_cannot_modify():
    assert can_modify_appointment(OTHER_CUSTOMER, APPT) is False


def test_ep_admin_cannot_modify_directly():
    """REQ-020: admin role in Phase 1 is view/monitor only, not modify."""
    assert can_modify_appointment(ADMIN, APPT) is False
