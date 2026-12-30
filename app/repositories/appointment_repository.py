"""BR-002: atomic slot reservation backed by the real Postgres EXCLUDE
constraint, so double-booking is impossible under concurrent requests --
not just discouraged by an app-level pre-check."""
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.models import Appointment
from app.services.lifecycle_service import validate_modifiable
from app.services.slot_service import AppointmentRange
from app.services.status_service import transition_status


class SlotConflictError(Exception):
    """Raised when the DB rejects an overlapping active appointment for
    the same provider. The caller reports this the same way it would
    report an application-level is_slot_available() miss."""


class AppointmentNotModifiableError(Exception):
    """Raised for BR-005/BR-006 violations (wrong status, or past)."""


class InvalidStatusTransitionError(Exception):
    """Raised for a BR-008 state-machine violation (distinct from the
    plain ValueError used for a not-found id, so callers can map each
    to the right HTTP status)."""


def list_appointment_ranges_for_provider(
    session: Session, provider_id: int, exclude_id: int | None = None
) -> list[AppointmentRange]:
    """Plain data for slot_service's pure functions (REQ-005/009 pre-checks)."""
    query = session.query(Appointment).filter(Appointment.provider_id == provider_id)
    if exclude_id is not None:
        query = query.filter(Appointment.id != exclude_id)
    return [
        AppointmentRange(start=a.start_time, end=a.end_time, status=a.status) for a in query.all()
    ]


def reserve_slot_atomically(
    session: Session,
    *,
    customer_id: int,
    provider_id: int,
    service_id: int,
    start_time: datetime,
    end_time: datetime,
) -> Appointment:
    appointment = Appointment(
        customer_id=customer_id,
        provider_id=provider_id,
        service_id=service_id,
        start_time=start_time,
        end_time=end_time,
        status="PENDING",
    )
    session.add(appointment)
    try:
        session.flush()  # triggers the EXCLUDE constraint check
    except IntegrityError as exc:
        session.rollback()
        raise SlotConflictError(
            f"provider {provider_id} already has a conflicting appointment "
            f"for {start_time} - {end_time}"
        ) from exc
    session.commit()
    return appointment


def reschedule_slot_atomically(
    session: Session,
    *,
    appointment_id: int,
    new_start_time: datetime,
    new_end_time: datetime,
    now: datetime,
) -> Appointment:
    """REQ-009: same row, new time -- the EXCLUDE constraint still
    guards it (another booking can't already hold the new slot)."""
    appointment = session.get(Appointment, appointment_id)
    if appointment is None:
        raise ValueError(f"no appointment with id {appointment_id}")
    if not validate_modifiable(appointment.status, appointment.start_time, now):
        raise AppointmentNotModifiableError(
            f"appointment {appointment_id} (status={appointment.status}) can't be rescheduled"
        )

    appointment.start_time = new_start_time
    appointment.end_time = new_end_time
    try:
        session.flush()  # re-triggers the EXCLUDE constraint check
    except IntegrityError as exc:
        session.rollback()
        raise SlotConflictError(
            f"provider {appointment.provider_id} already has a conflicting appointment "
            f"for {new_start_time} - {new_end_time}"
        ) from exc
    session.commit()
    return appointment


def update_status(session: Session, *, appointment_id: int, new_status: str) -> Appointment:
    """REQ-016: BR-008 state machine, enforced before the write."""
    appointment = session.get(Appointment, appointment_id)
    if appointment is None:
        raise ValueError(f"no appointment with id {appointment_id}")
    try:
        appointment.status = transition_status(appointment.status, new_status)
    except ValueError as exc:
        raise InvalidStatusTransitionError(str(exc)) from exc
    session.commit()
    return appointment
