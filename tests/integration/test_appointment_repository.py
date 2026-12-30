"""BR-002 real-DB evidence: the EXCLUDE constraint, not a mock, rejects
overlapping active appointments for the same provider."""
from datetime import datetime, timezone

import pytest

from app.models.models import Service, User
from app.repositories.appointment_repository import (
    AppointmentNotModifiableError,
    InvalidStatusTransitionError,
    SlotConflictError,
    list_appointment_ranges_for_provider,
    reschedule_slot_atomically,
    reserve_slot_atomically,
    update_status,
)


def _seed_user_service(session, role):
    user = User(
        email=f"{role.lower()}@test.com",
        password_hash="x",
        password_salt="y",
        role=role,
        name=role.title(),
    )
    session.add(user)
    session.flush()
    service = Service(provider_id=user.id, name="Haircut", is_active=True, duration_minutes=30)
    session.add(service)
    session.flush()
    return user, service


def test_ep_first_reservation_in_a_free_slot_succeeds(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    assert appt.id is not None
    assert appt.status == "PENDING"


def test_ep_overlapping_reservation_same_provider_is_rejected_by_db(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    other_customer, _ = _seed_user_service(db_session, "CUSTOMER2")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )

    with pytest.raises(SlotConflictError):
        reserve_slot_atomically(
            db_session,
            customer_id=other_customer.id,
            provider_id=provider.id,
            service_id=service.id,
            start_time=datetime(2026, 1, 5, 9, 15, tzinfo=timezone.utc),
            end_time=datetime(2026, 1, 5, 9, 45, tzinfo=timezone.utc),
        )


def test_ep_non_overlapping_reservation_same_provider_succeeds(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    other_customer, _ = _seed_user_service(db_session, "CUSTOMER2")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )

    second = reserve_slot_atomically(
        db_session,
        customer_id=other_customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc),
    )
    assert second.id is not None


def test_ep_overlapping_reservation_different_provider_succeeds(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    other_customer, _ = _seed_user_service(db_session, "CUSTOMER2")
    provider_a, service_a = _seed_user_service(db_session, "PROVIDER")
    provider_b, service_b = _seed_user_service(db_session, "PROVIDER2")

    reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider_a.id,
        service_id=service_a.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )

    second = reserve_slot_atomically(
        db_session,
        customer_id=other_customer.id,
        provider_id=provider_b.id,
        service_id=service_b.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    assert second.id is not None


def test_ep_cancelled_appointment_does_not_block_overlapping_slot(db_session):
    """Partial EXCLUDE (WHERE status IN ('PENDING','CONFIRMED')) must let
    a new active reservation through when the only overlap is CANCELLED."""
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    other_customer, _ = _seed_user_service(db_session, "CUSTOMER2")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    cancelled = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    cancelled.status = "CANCELLED"
    db_session.commit()

    second = reserve_slot_atomically(
        db_session,
        customer_id=other_customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 15, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 45, tzinfo=timezone.utc),
    )
    assert second.id is not None


# --- REQ-009: reschedule ---

def test_ep_reschedule_to_a_free_slot_succeeds(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    moved = reschedule_slot_atomically(
        db_session,
        appointment_id=appt.id,
        new_start_time=datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc),
        new_end_time=datetime(2026, 1, 6, 9, 30, tzinfo=timezone.utc),
        now=now,
    )
    assert moved.start_time == datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc)


def test_ep_reschedule_into_a_taken_slot_is_rejected(db_session):
    customer, other_customer = (
        _seed_user_service(db_session, "CUSTOMER")[0],
        _seed_user_service(db_session, "CUSTOMER2")[0],
    )
    provider, service = _seed_user_service(db_session, "PROVIDER")

    target = reserve_slot_atomically(
        db_session,
        customer_id=other_customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 6, 9, 30, tzinfo=timezone.utc),
    )
    movable = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(SlotConflictError):
        reschedule_slot_atomically(
            db_session,
            appointment_id=movable.id,
            new_start_time=target.start_time,
            new_end_time=target.end_time,
            now=now,
        )


def test_ep_reschedule_a_cancelled_appointment_is_rejected(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    appt.status = "CANCELLED"
    db_session.commit()

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(AppointmentNotModifiableError):
        reschedule_slot_atomically(
            db_session,
            appointment_id=appt.id,
            new_start_time=datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc),
            new_end_time=datetime(2026, 1, 6, 9, 30, tzinfo=timezone.utc),
            now=now,
        )


# --- REQ-016: status update ---

def test_ep_valid_status_transition_persists(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    updated = update_status(db_session, appointment_id=appt.id, new_status="CONFIRMED")
    assert updated.status == "CONFIRMED"


def test_ep_invalid_status_transition_is_rejected(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    with pytest.raises(InvalidStatusTransitionError):
        update_status(db_session, appointment_id=appt.id, new_status="COMPLETED")


def test_ep_reschedule_nonexistent_appointment_raises(db_session):
    with pytest.raises(ValueError):
        reschedule_slot_atomically(
            db_session,
            appointment_id=999999,
            new_start_time=datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc),
            new_end_time=datetime(2026, 1, 6, 9, 30, tzinfo=timezone.utc),
            now=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )


def test_ep_update_status_nonexistent_appointment_raises(db_session):
    with pytest.raises(ValueError):
        update_status(db_session, appointment_id=999999, new_status="CONFIRMED")


# --- list_appointment_ranges_for_provider (used by REQ-005/009 pre-checks) ---

def test_ep_list_appointment_ranges_excludes_given_id(db_session):
    customer, _ = _seed_user_service(db_session, "CUSTOMER")
    provider, service = _seed_user_service(db_session, "PROVIDER")

    a1 = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
    )
    a2 = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 1, 6, 9, 30, tzinfo=timezone.utc),
    )
    ranges = list_appointment_ranges_for_provider(db_session, provider.id, exclude_id=a1.id)
    assert len(ranges) == 1
    assert ranges[0].start == a2.start_time
