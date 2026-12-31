"""Server-rendered Jinja2 frontend covering all 20 requirements. Reuses
the same repository/service functions as the JSON API (never calls the
JSON endpoints over HTTP) -- same layered architecture, a second
presentation layer on top of it. Auth state is carried in an HttpOnly
cookie holding the same JWT the API issues; the bearer-header JSON API
is untouched."""
from datetime import date, datetime, time, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db
from app.auth.jwt import InvalidTokenError, decode_access_token
from app.auth.service import InvalidCredentialsError, login as auth_login
from app.models.models import Appointment, Service, ScheduleException, User, WorkingPeriod
from app.repositories.appointment_repository import (
    AppointmentNotModifiableError,
    InvalidStatusTransitionError,
    SlotConflictError,
    list_appointment_ranges_for_provider,
    reschedule_slot_atomically,
    reserve_slot_atomically,
    update_status,
)
from app.repositories.schedule_repository import (
    BlockedExceptionConflictError,
    InvalidWorkingPeriodError,
    OverlappingWorkingPeriodError,
    add_exception,
    add_working_period,
    get_exceptions,
    get_working_periods,
)
from app.repositories.service_repository import (
    InvalidServiceDefinitionError,
    ServiceHasActiveAppointmentsError,
    create_service,
    deactivate_service,
    list_active_services,
)
from app.repositories.user_repository import EmailAlreadyRegisteredError, create_user, set_user_active, WeakPasswordError
from app.services.authorization_service import Appointment as AuthAppointment, User as AuthUser, can_modify_appointment
from app.services.cancellation_service import check_cancellation_window
from app.services.lead_time_service import check_lead_time
from app.services.lifecycle_service import validate_modifiable
from app.services.listing_service import (
    DEPARTMENTS,
    AppointmentRecord,
    booking_history,
    clean_department,
    is_provider_profile_viewable,
    upcoming_appointments,
)
from app.services.slot_service import AMMAN_TZ, Exception_, WorkingPeriod as WorkingPeriodData, generate_available_slots, is_slot_available
from app.services.status_service import ALLOWED_TRANSITIONS, Status

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))

templates.env.globals["departments"] = DEPARTMENTS
# the DB may return any UTC offset; pages always show Amman time (BR-014)
templates.env.filters["amman"] = lambda moment: moment.astimezone(AMMAN_TZ)

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _now() -> datetime:
    return datetime.now(AMMAN_TZ)


def _current_user(request: Request, db: Session) -> User | None:
    token = request.cookies.get("access_token")
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except InvalidTokenError:
        return None
    user = db.get(User, payload["user_id"])
    if user is None or not user.is_active:
        return None
    return user


def _render(request: Request, db: Session, template: str, **extra):
    return templates.TemplateResponse(
        request, template, {"current_user": _current_user(request, db), **extra}
    )


def _redirect(url: str, error: str | None = None, msg: str | None = None) -> RedirectResponse:
    if error:
        url += f"?error={error}"
    elif msg:
        url += f"?msg={msg}"
    return RedirectResponse(url, status_code=303)


def _periods_and_exceptions(db: Session, provider_id: int, target_date: date):
    periods = get_working_periods(db, provider_id, target_date.weekday())
    periods = [WorkingPeriodData(day_of_week=p.day_of_week, start_time=p.start_time, end_time=p.end_time) for p in periods]
    exceptions = get_exceptions(db, provider_id, target_date)
    exceptions = [Exception_(date=e.date, start_time=e.start_time, end_time=e.end_time, kind=e.kind) for e in exceptions]
    return periods, exceptions


# --- public: browse + provider profile + slot search (REQ-003/004/005) ---

@router.get("/")
def index(request: Request, db: Session = Depends(get_db), department: str | None = None):
    return _render(request, db, "index.html", services=list_active_services(db), department=department)


@router.get("/provider-profile/{provider_id}")
def provider_profile(
    provider_id: int, request: Request, db: Session = Depends(get_db),
    service_id: int | None = None, for_date: date | None = None,
):
    provider = db.get(User, provider_id)
    if provider is None or provider.role != "PROVIDER" or not is_provider_profile_viewable(provider.is_active):
        return _redirect("/", error="provider not found")

    services = db.query(Service).filter(Service.provider_id == provider_id, Service.is_active.is_(True)).all()
    working_periods = db.query(WorkingPeriod).filter(WorkingPeriod.provider_id == provider_id).order_by(WorkingPeriod.day_of_week).all()

    slots = None
    if service_id is not None and for_date is not None:
        service = db.get(Service, service_id)
        if service is not None and service.is_active:
            periods, exceptions = _periods_and_exceptions(db, provider_id, for_date)
            appointments = list_appointment_ranges_for_provider(db, provider_id)
            slots = generate_available_slots(for_date, service.duration_minutes, periods, exceptions, appointments)

    return _render(
        request, db, "provider_profile.html",
        provider=provider, services=services, working_periods=working_periods, day_names=DAY_NAMES,
        selected_service_id=service_id, selected_date=for_date, slots=slots,
        days=[_now().date() + timedelta(days=n) for n in range(14)],
    )


# --- auth (REQ-001/002/011) ---

@router.get("/register")
def register_form(request: Request, db: Session = Depends(get_db)):
    return _render(request, db, "register.html")


@router.post("/register")
def register_submit(
    db: Session = Depends(get_db), name: str = Form(...), email: str = Form(...),
    password: str = Form(...), role: str = Form(...), bio: str = Form(""),
    department: str = Form("Other"),
):
    try:
        user = create_user(db, email=email, password=password, name=name, role=role)
    except (EmailAlreadyRegisteredError, WeakPasswordError) as exc:
        return _redirect("/register", error=str(exc))
    user.bio = bio or None
    user.department = clean_department(department)
    db.commit()
    return _redirect("/login", msg="account created, please log in")


@router.get("/login")
def login_form(request: Request, db: Session = Depends(get_db)):
    return _render(request, db, "login.html")


@router.post("/login")
def login_submit(db: Session = Depends(get_db), email: str = Form(...), password: str = Form(...)):
    try:
        token = auth_login(db, email, password)
    except InvalidCredentialsError as exc:
        return _redirect("/login", error=str(exc))
    user = db.query(User).filter(User.email == email.strip().lower()).one()
    destination = {"CUSTOMER": "/customer/dashboard", "PROVIDER": "/provider/dashboard", "ADMIN": "/admin/dashboard"}[user.role]
    response = RedirectResponse(destination, status_code=303)
    response.set_cookie("access_token", token, httponly=True, max_age=3600, samesite="lax")
    return response


@router.get("/logout")
def logout():
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie("access_token")
    return response


# --- customer (REQ-006/007/008/009/010) ---

@router.post("/customer/book")
def customer_book(
    request: Request, db: Session = Depends(get_db), service_id: int = Form(...), start_time: str = Form(...),
):
    user = _current_user(request, db)
    if user is None or user.role != "CUSTOMER":
        return _redirect("/login", error="log in as a customer to book")

    service = db.get(Service, service_id)
    if service is None or not service.is_active:
        return _redirect("/", error="service not found")

    start = datetime.fromisoformat(start_time)
    now = _now()
    if not check_lead_time(start, now):
        return _redirect(f"/provider-profile/{service.provider_id}", error="start time must be at least 30 minutes from now")

    end = start + timedelta(minutes=service.duration_minutes)
    periods, exceptions = _periods_and_exceptions(db, service.provider_id, start.date())
    appointments = list_appointment_ranges_for_provider(db, service.provider_id)
    if not is_slot_available(start, end, periods, exceptions, appointments):
        return _redirect(f"/provider-profile/{service.provider_id}", error="slot is not available")

    try:
        reserve_slot_atomically(
            db, customer_id=user.id, provider_id=service.provider_id, service_id=service.id,
            start_time=start, end_time=end,
        )
    except SlotConflictError as exc:
        return _redirect(f"/provider-profile/{service.provider_id}", error=str(exc))
    return _redirect("/customer/dashboard", msg="booked")


@router.get("/customer/dashboard")
def customer_dashboard(request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "CUSTOMER":
        return _redirect("/login", error="log in as a customer")
    rows = db.query(Appointment).filter(Appointment.customer_id == user.id).all()
    history = booking_history(
        [AppointmentRecord(id=a.id, customer_id=a.customer_id, provider_id=a.provider_id, start_time=a.start_time, status=a.status) for a in rows],
        user.id,
    )
    # keep end_time/service name alongside -- AppointmentRecord drops them, so
    # look the originals back up by id for display.
    by_id = {a.id: a for a in rows}
    history = [by_id[h.id] for h in history]
    service_names = {s.id: s.name for s in db.query(Service).filter(Service.id.in_([a.service_id for a in rows])).all()}
    return _render(request, db, "customer_dashboard.html", history=history, service_names=service_names, now=_now())


def _own_appointment_or_redirect(db: Session, user: User, appointment_id: int):
    appointment = db.get(Appointment, appointment_id)
    if appointment is None:
        return None, _redirect("/customer/dashboard", error="appointment not found")
    auth_user = AuthUser(id=user.id, role=user.role)
    auth_appt = AuthAppointment(id=appointment.id, customer_id=appointment.customer_id, provider_id=appointment.provider_id)
    if not can_modify_appointment(auth_user, auth_appt):
        return None, _redirect("/customer/dashboard", error="not authorized")
    return appointment, None


@router.post("/customer/appointments/{appointment_id}/cancel")
def customer_cancel(appointment_id: int, request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "CUSTOMER":
        return _redirect("/login", error="log in as a customer")

    appointment, redirect = _own_appointment_or_redirect(db, user, appointment_id)
    if redirect:
        return redirect

    now = _now()
    if not validate_modifiable(appointment.status, appointment.start_time, now):
        return _redirect("/customer/dashboard", error="appointment can no longer be modified")
    if not check_cancellation_window(appointment.start_time, now):
        return _redirect("/customer/dashboard", error="past the cancellation deadline")

    try:
        update_status(db, appointment_id=appointment_id, new_status="CANCELLED")
    except InvalidStatusTransitionError as exc:
        return _redirect("/customer/dashboard", error=str(exc))
    return _redirect("/customer/dashboard", msg="cancelled")


@router.post("/customer/appointments/{appointment_id}/reschedule")
def customer_reschedule(
    appointment_id: int, request: Request, db: Session = Depends(get_db), start_time: str = Form(...),
):
    user = _current_user(request, db)
    if user is None or user.role != "CUSTOMER":
        return _redirect("/login", error="log in as a customer")

    appointment, redirect = _own_appointment_or_redirect(db, user, appointment_id)
    if redirect:
        return redirect

    new_start = datetime.fromisoformat(start_time).replace(tzinfo=AMMAN_TZ)
    now = _now()
    if not check_lead_time(new_start, now):
        return _redirect("/customer/dashboard", error="new start time must be at least 30 minutes from now")
    if not check_cancellation_window(appointment.start_time, now):
        return _redirect("/customer/dashboard", error="past the cancellation deadline")

    service = db.get(Service, appointment.service_id)
    new_end = new_start + timedelta(minutes=service.duration_minutes)
    periods, exceptions = _periods_and_exceptions(db, appointment.provider_id, new_start.date())
    others = list_appointment_ranges_for_provider(db, appointment.provider_id, exclude_id=appointment_id)
    if not is_slot_available(new_start, new_end, periods, exceptions, others):
        return _redirect("/customer/dashboard", error="new slot is not available")

    try:
        reschedule_slot_atomically(db, appointment_id=appointment_id, new_start_time=new_start, new_end_time=new_end, now=now)
    except (SlotConflictError, AppointmentNotModifiableError) as exc:
        return _redirect("/customer/dashboard", error=str(exc))
    return _redirect("/customer/dashboard", msg="rescheduled")


# --- provider (REQ-012/013/014/015/016) ---

@router.get("/provider/dashboard")
def provider_dashboard(request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")

    services = db.query(Service).filter(Service.provider_id == user.id).all()
    working_periods = db.query(WorkingPeriod).filter(WorkingPeriod.provider_id == user.id).order_by(WorkingPeriod.day_of_week).all()
    exceptions = db.query(ScheduleException).filter(ScheduleException.provider_id == user.id).order_by(ScheduleException.date).all()
    rows = db.query(Appointment).filter(Appointment.provider_id == user.id).all()
    upcoming = upcoming_appointments(
        [AppointmentRecord(id=a.id, customer_id=a.customer_id, provider_id=a.provider_id, start_time=a.start_time, status=a.status) for a in rows],
        user.id, _now(),
    )
    by_id = {a.id: a for a in rows}
    upcoming = [by_id[u.id] for u in upcoming]
    service_names = {s.id: s.name for s in services}
    allowed_transitions = {a.id: sorted(t.value for t in ALLOWED_TRANSITIONS[Status(a.status)]) for a in upcoming}

    return _render(
        request, db, "provider_dashboard.html", services=services, working_periods=working_periods,
        day_names=DAY_NAMES, day_names_enum=list(enumerate(DAY_NAMES)), exceptions=exceptions,
        upcoming=upcoming, service_names=service_names, allowed_transitions=allowed_transitions,
    )


@router.post("/provider/services")
def provider_add_service(
    request: Request, db: Session = Depends(get_db), name: str = Form(...),
    duration_minutes: int = Form(...), description: str = Form(""),
):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    try:
        create_service(db, provider_id=user.id, name=name, duration_minutes=duration_minutes, description=description or None)
    except InvalidServiceDefinitionError as exc:
        return _redirect("/provider/dashboard", error=str(exc))
    return _redirect("/provider/dashboard", msg="service added")


@router.post("/provider/services/{service_id}/deactivate")
def provider_deactivate_service(service_id: int, request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    service = db.get(Service, service_id)
    if service is None or service.provider_id != user.id:
        return _redirect("/provider/dashboard", error="not your service")
    try:
        deactivate_service(db, service_id)
    except ServiceHasActiveAppointmentsError as exc:
        return _redirect("/provider/dashboard", error=str(exc))
    return _redirect("/provider/dashboard", msg="service deactivated")


@router.post("/provider/working-hours")
def provider_add_working_hours(
    request: Request, db: Session = Depends(get_db), day_of_week: int = Form(...),
    start_time: str = Form(...), end_time: str = Form(...),
):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    try:
        add_working_period(
            db, provider_id=user.id, day_of_week=day_of_week,
            start_time=time.fromisoformat(start_time), end_time=time.fromisoformat(end_time),
        )
    except (InvalidWorkingPeriodError, OverlappingWorkingPeriodError) as exc:
        return _redirect("/provider/dashboard", error=str(exc))
    return _redirect("/provider/dashboard", msg="working hours added")


@router.post("/provider/working-hours/{period_id}/delete")
def provider_delete_working_hours(period_id: int, request: Request, db: Session = Depends(get_db)):
    """Bookings already made in this period stay; only new bookings stop."""
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    deleted = db.query(WorkingPeriod).filter(WorkingPeriod.id == period_id, WorkingPeriod.provider_id == user.id).delete()
    db.commit()
    if not deleted:
        return _redirect("/provider/dashboard", error="not your working hours")
    return _redirect("/provider/dashboard", msg="working hours removed")


@router.post("/provider/profile")
def provider_update_profile(
    request: Request, db: Session = Depends(get_db), department: str = Form(...), bio: str = Form(""),
):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    user.department = clean_department(department)
    user.bio = bio or None
    db.commit()
    return _redirect("/provider/dashboard", msg="profile saved")


@router.post("/provider/exceptions")
def provider_add_exception(
    request: Request, db: Session = Depends(get_db), for_date: str = Form(..., alias="date"),
    start_time: str = Form(...), end_time: str = Form(...), kind: str = Form(...),
):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    try:
        add_exception(
            db, provider_id=user.id, for_date=date.fromisoformat(for_date),
            start_time=time.fromisoformat(start_time), end_time=time.fromisoformat(end_time), kind=kind,
        )
    except BlockedExceptionConflictError as exc:
        return _redirect("/provider/dashboard", error=f"BR-013: {exc}")
    return _redirect("/provider/dashboard", msg="exception added")


@router.post("/provider/appointments/{appointment_id}/status")
def provider_update_status(
    appointment_id: int, request: Request, db: Session = Depends(get_db), status: str = Form(...),
):
    user = _current_user(request, db)
    if user is None or user.role != "PROVIDER":
        return _redirect("/login", error="log in as a provider")
    appointment = db.get(Appointment, appointment_id)
    if appointment is None or appointment.provider_id != user.id:
        return _redirect("/provider/dashboard", error="not your appointment")
    try:
        update_status(db, appointment_id=appointment_id, new_status=status)
    except InvalidStatusTransitionError as exc:
        return _redirect("/provider/dashboard", error=str(exc))
    return _redirect("/provider/dashboard", msg="status updated")


# --- admin (REQ-017/018/019/020) ---

@router.get("/admin/dashboard")
def admin_dashboard(
    request: Request, db: Session = Depends(get_db),
    provider_id: int | None = None, customer_id: int | None = None, status: str | None = None,
):
    user = _current_user(request, db)
    if user is None or user.role != "ADMIN":
        return _redirect("/login", error="log in as an admin")

    query = db.query(Appointment)
    if provider_id is not None:
        query = query.filter(Appointment.provider_id == provider_id)
    if customer_id is not None:
        query = query.filter(Appointment.customer_id == customer_id)
    if status:
        query = query.filter(Appointment.status == status)

    return _render(
        request, db, "admin_dashboard.html",
        users=db.query(User).all(), all_services=db.query(Service).all(), appointments=query.all(),
    )


@router.post("/admin/dashboard/users/{user_id}/activate")
def admin_activate_user(user_id: int, request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "ADMIN":
        return _redirect("/login", error="log in as an admin")
    try:
        set_user_active(db, user_id, is_active=True)
    except ValueError as exc:
        return _redirect("/admin/dashboard", error=str(exc))
    return _redirect("/admin/dashboard", msg="user activated")


@router.post("/admin/dashboard/users/{user_id}/deactivate")
def admin_deactivate_user(user_id: int, request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "ADMIN":
        return _redirect("/login", error="log in as an admin")
    try:
        set_user_active(db, user_id, is_active=False)
    except ValueError as exc:
        return _redirect("/admin/dashboard", error=str(exc))
    return _redirect("/admin/dashboard", msg="user deactivated")


@router.post("/admin/services/{service_id}/deactivate")
def admin_deactivate_service(service_id: int, request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    if user is None or user.role != "ADMIN":
        return _redirect("/login", error="log in as an admin")
    try:
        deactivate_service(db, service_id)
    except ServiceHasActiveAppointmentsError as exc:
        return _redirect("/admin/dashboard", error=str(exc))
    return _redirect("/admin/dashboard", msg="service deactivated")

