"""Real-DB evidence for REQ-013/014 (BR-011/012/013)."""
from datetime import date, datetime, time

import pytest

from app.repositories.appointment_repository import reserve_slot_atomically
from app.repositories.schedule_repository import (
    BlockedExceptionConflictError,
    InvalidWorkingPeriodError,
    OverlappingWorkingPeriodError,
    add_exception,
    add_working_period,
    get_exceptions,
    get_working_periods,
)
from app.repositories.service_repository import create_service
from app.repositories.user_repository import create_user
from app.services.slot_service import AMMAN_TZ


def _provider_and_customer(session):
    provider = create_user(session, email="p@test.com", password="Passw0rd1", name="P", role="PROVIDER")
    customer = create_user(session, email="c@test.com", password="Passw0rd1", name="C", role="CUSTOMER")
    return provider, customer


def test_ep_add_valid_working_period_succeeds(db_session):
    provider, _ = _provider_and_customer(db_session)
    period = add_working_period(
        db_session, provider_id=provider.id, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
    )
    assert period in get_working_periods(db_session, provider.id, 0)


def test_ep_invalid_period_start_after_end_rejected(db_session):
    provider, _ = _provider_and_customer(db_session)
    with pytest.raises(InvalidWorkingPeriodError):
        add_working_period(
            db_session, provider_id=provider.id, day_of_week=0, start_time=time(12, 0), end_time=time(9, 0)
        )


def test_ep_overlapping_period_same_day_rejected(db_session):
    provider, _ = _provider_and_customer(db_session)
    add_working_period(
        db_session, provider_id=provider.id, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
    )
    with pytest.raises(OverlappingWorkingPeriodError):
        add_working_period(
            db_session, provider_id=provider.id, day_of_week=0, start_time=time(11, 0), end_time=time(13, 0)
        )


def test_ep_blocked_exception_with_no_conflict_succeeds(db_session):
    provider, _ = _provider_and_customer(db_session)
    exc = add_exception(
        db_session,
        provider_id=provider.id,
        for_date=date(2026, 1, 5),
        start_time=time(13, 0),
        end_time=time(14, 0),
        kind="BLOCKED",
    )
    assert exc in get_exceptions(db_session, provider.id, date(2026, 1, 5))


def test_ep_blocked_exception_conflicting_with_appointment_rejected(db_session):
    provider, customer = _provider_and_customer(db_session)
    service = create_service(db_session, provider_id=provider.id, name="Haircut", duration_minutes=30)
    reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service.id,
        start_time=datetime(2026, 1, 5, 9, 0, tzinfo=AMMAN_TZ),
        end_time=datetime(2026, 1, 5, 9, 30, tzinfo=AMMAN_TZ),
    )
    with pytest.raises(BlockedExceptionConflictError):
        add_exception(
            db_session,
            provider_id=provider.id,
            for_date=date(2026, 1, 5),
            start_time=time(9, 0),
            end_time=time(10, 0),
            kind="BLOCKED",
        )


def test_ep_added_exception_skips_the_blocked_conflict_check(db_session):
    provider, _ = _provider_and_customer(db_session)
    exc = add_exception(
        db_session,
        provider_id=provider.id,
        for_date=date(2026, 1, 5),
        start_time=time(17, 0),
        end_time=time(18, 0),
        kind="ADDED",
    )
    assert exc in get_exceptions(db_session, provider.id, date(2026, 1, 5))
