"""Real-DB evidence for REQ-012/019."""
from datetime import datetime, timezone

import pytest

from app.repositories.appointment_repository import reserve_slot_atomically
from app.repositories.service_repository import (
    InvalidServiceDefinitionError,
    ServiceHasActiveAppointmentsError,
    create_service,
    deactivate_service,
    list_active_services,
)
from app.repositories.user_repository import create_user


def _provider_and_customer(session):
    provider = create_user(session, email="p@test.com", password="Passw0rd1", name="P", role="PROVIDER")
    customer = create_user(session, email="c@test.com", password="Passw0rd1", name="C", role="CUSTOMER")
    return provider, customer


def test_ep_create_valid_service_succeeds(db_session):
    provider, _ = _provider_and_customer(db_session)
    service = create_service(db_session, provider_id=provider.id, name="Haircut", duration_minutes=30)
    assert service.id is not None
    assert service in list_active_services(db_session)


def test_ep_create_service_with_blank_name_rejected(db_session):
    provider, _ = _provider_and_customer(db_session)
    with pytest.raises(InvalidServiceDefinitionError):
        create_service(db_session, provider_id=provider.id, name="   ", duration_minutes=30)


def test_ep_deactivate_service_with_no_appointments_succeeds(db_session):
    provider, _ = _provider_and_customer(db_session)
    service = create_service(db_session, provider_id=provider.id, name="Haircut", duration_minutes=30)
    deactivated = deactivate_service(db_session, service.id)
    assert deactivated.is_active is False
    assert deactivated not in list_active_services(db_session)


def test_ep_deactivate_service_with_active_appointment_rejected(db_session):
    provider, customer = _provider_and_customer(db_session)
    service = create_service(db_session, provider_id=provider.id, name="Haircut", duration_minutes=30)
    reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    with pytest.raises(ServiceHasActiveAppointmentsError):
        deactivate_service(db_session, service.id)


def test_ep_deactivate_nonexistent_service_raises(db_session):
    with pytest.raises(ValueError):
        deactivate_service(db_session, 999999)
