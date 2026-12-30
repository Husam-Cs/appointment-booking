"""REQ-005/006/007/008/009/010/015/016/020."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db, require_role
from app.models.models import Appointment, Service, User as UserModel
from app.repositories.appointment_repository import (
    list_appointment_ranges_for_provider,
    reschedule_slot_atomically,
    reserve_slot_atomically,
    update_status,
)
from app.repositories.schedule_repository import get_exceptions, get_working_periods
from app.schemas.schemas import (
    AppointmentOut,
    BookRequest,
    RescheduleRequest,
    SlotOut,
    StatusUpdateRequest,
)
from app.services.authorization_service import Appointment as AuthAppointment, User as AuthUser, \
    can_modify_appointment, can_view_appointment
from app.services.cancellation_service import check_cancellation_window
from app.services.lead_time_service import check_lead_time
from app.services.lifecycle_service import validate_modifiable
from app.services.listing_service import booking_history, upcoming_appointments
from app.services.slot_service import AMMAN_TZ, Exception_, WorkingPeriod, generate_available_slots, is_slot_available

router = APIRouter(prefix="/appointments", tags=["appointments"])


def _now() -> datetime:
    """BR-014: one system-wide timezone."""
    return datetime.now(AMMAN_TZ)


def _periods_and_exceptions(db: Session, provider_id: int, target_date: date):
    periods = get_working_periods(db, provider_id, target_date.weekday())
    periods = [WorkingPeriod(day_of_week=p.day_of_week, start_time=p.start_time, end_time=p.end_time) for p in periods]
    exceptions = get_exceptions(db, provider_id, target_date)
    exceptions = [
        Exception_(date=e.date, start_time=e.start_time, end_time=e.end_time, kind=e.kind) for e in exceptions
    ]
    return periods, exceptions


@router.get("/slots", response_model=list[SlotOut])
def search_slots(service_id: int, for_date: date, db: Session = Depends(get_db)):
    """REQ-005: public -- no login required."""
    service = db.get(Service, service_id)
    if service is None or not service.is_active:
        raise HTTPException(status_code=404, detail="service not found")

    periods, exceptions = _periods_and_exceptions(db, service.provider_id, for_date)
    appointments = list_appointment_ranges_for_provider(db, service.provider_id)
    slots = generate_available_slots(for_date, service.duration_minutes, periods, exceptions, appointments)
    return [SlotOut(start_time=s, end_time=e) for s, e in slots]


@router.post("", response_model=AppointmentOut, status_code=201)
def book_appointment(
    payload: BookRequest,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role("CUSTOMER")),
):
    """REQ-006."""
    service = db.get(Service, payload.service_id)
    if service is None or not service.is_active:
        raise HTTPException(status_code=404, detail="service not found")

    now = _now()
    if not check_lead_time(payload.start_time, now):
        raise HTTPException(status_code=400, detail="start time must be at least 30 minutes from now")

    end_time = payload.start_time + timedelta(minutes=service.duration_minutes)
    periods, exceptions = _periods_and_exceptions(db, service.provider_id, payload.start_time.date())
    appointments = list_appointment_ranges_for_provider(db, service.provider_id)
    if not is_slot_available(payload.start_time, end_time, periods, exceptions, appointments):
        raise HTTPException(status_code=409, detail="slot is not available")

    return reserve_slot_atomically(
        db,
        customer_id=current_user.id,
        provider_id=service.provider_id,
        service_id=service.id,
        start_time=payload.start_time,
        end_time=end_time,
    )


def _require_appointment(db: Session, appointment_id: int) -> Appointment:
    appointment = db.get(Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=404, detail="appointment not found")
    return appointment


@router.get("/{appointment_id}", response_model=AppointmentOut)
def view_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role("CUSTOMER", "PROVIDER", "ADMIN")),
):
    """REQ-007 (and REQ-020 for admin, viewing a single appointment)."""
    appointment = _require_appointment(db, appointment_id)
    auth_user = AuthUser(id=current_user.id, role=current_user.role)
    auth_appt = AuthAppointment(id=appointment.id, customer_id=appointment.customer_id, provider_id=appointment.provider_id)
    if not can_view_appointment(auth_user, auth_appt):
        raise HTTPException(status_code=403, detail="not authorized")
    return appointment


@router.post("/{appointment_id}/cancel", response_model=AppointmentOut)
def cancel_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role("CUSTOMER")),
):
    """REQ-008."""
    appointment = _require_appointment(db, appointment_id)
    auth_user = AuthUser(id=current_user.id, role=current_user.role)
    auth_appt = AuthAppointment(id=appointment.id, customer_id=appointment.customer_id, provider_id=appointment.provider_id)
    if not can_modify_appointment(auth_user, auth_appt):
        raise HTTPException(status_code=403, detail="not authorized")

    now = _now()
    if not validate_modifiable(appointment.status, appointment.start_time, now):
        raise HTTPException(status_code=409, detail="appointment can no longer be modified")
    if not check_cancellation_window(appointment.start_time, now):
        raise HTTPException(status_code=409, detail="past the cancellation deadline")

    return update_status(db, appointment_id=appointment_id, new_status="CANCELLED")


@router.post("/{appointment_id}/reschedule", response_model=AppointmentOut)
def reschedule_appointment(
    appointment_id: int,
    payload: RescheduleRequest,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role("CUSTOMER")),
):
    """REQ-009."""
    appointment = _require_appointment(db, appointment_id)
    auth_user = AuthUser(id=current_user.id, role=current_user.role)
    auth_appt = AuthAppointment(id=appointment.id, customer_id=appointment.customer_id, provider_id=appointment.provider_id)
    if not can_modify_appointment(auth_user, auth_appt):
        raise HTTPException(status_code=403, detail="not authorized")

    now = _now()
    if not check_lead_time(payload.start_time, now):
        raise HTTPException(status_code=400, detail="new start time must be at least 30 minutes from now")
    if not check_cancellation_window(appointment.start_time, now):
        raise HTTPException(status_code=409, detail="past the cancellation deadline")

    service = db.get(Service, appointment.service_id)
    new_end_time = payload.start_time + timedelta(minutes=service.duration_minutes)

    periods, exceptions = _periods_and_exceptions(db, appointment.provider_id, payload.start_time.date())
    other_appointments = list_appointment_ranges_for_provider(db, appointment.provider_id, exclude_id=appointment_id)
    if not is_slot_available(payload.start_time, new_end_time, periods, exceptions, other_appointments):
        raise HTTPException(status_code=409, detail="new slot is not available")

    return reschedule_slot_atomically(
        db,
        appointment_id=appointment_id,
        new_start_time=payload.start_time,
        new_end_time=new_end_time,
        now=now,
    )


@router.get("/history/mine", response_model=list[AppointmentOut])
def my_booking_history(
    db: Session = Depends(get_db), current_user: UserModel = Depends(require_role("CUSTOMER"))
):
    """REQ-010."""
    rows = db.query(Appointment).filter(Appointment.customer_id == current_user.id).all()
    return booking_history(rows, current_user.id)


@router.get("/upcoming/mine", response_model=list[AppointmentOut])
def my_upcoming_appointments(
    db: Session = Depends(get_db), current_user: UserModel = Depends(require_role("PROVIDER"))
):
    """REQ-015."""
    rows = db.query(Appointment).filter(Appointment.provider_id == current_user.id).all()
    return upcoming_appointments(rows, current_user.id, _now())


@router.post("/{appointment_id}/status", response_model=AppointmentOut)
def set_status(
    appointment_id: int,
    payload: StatusUpdateRequest,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role("PROVIDER")),
):
    """REQ-016."""
    appointment = _require_appointment(db, appointment_id)
    if appointment.provider_id != current_user.id:
        raise HTTPException(status_code=403, detail="not your appointment")

    return update_status(db, appointment_id=appointment_id, new_status=payload.status)


@router.get("/all/monitor", response_model=list[AppointmentOut])
def monitor_all_appointments(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role("ADMIN")),
    provider_id: int | None = None,
    customer_id: int | None = None,
    status: str | None = None,
):
    """REQ-020."""
    query = db.query(Appointment)
    if provider_id is not None:
        query = query.filter(Appointment.provider_id == provider_id)
    if customer_id is not None:
        query = query.filter(Appointment.customer_id == customer_id)
    if status is not None:
        query = query.filter(Appointment.status == status)
    return query.all()
