"""REQ-013/014: working hours and availability exceptions. BR-011/012
(period validity/overlap) and BR-013 (BLOCKED vs. appointments) are
checked here before writing, reusing slot_service's pure functions."""
from datetime import date, datetime, time

from sqlalchemy.orm import Session

from app.models.models import Appointment, ScheduleException, WorkingPeriod
from app.services.slot_service import (
    AMMAN_TZ,
    AppointmentRange,
    WorkingPeriod as WorkingPeriodData,
    exception_conflicts_with_appointments,
    is_valid_period,
    period_overlaps_existing,
)


class InvalidWorkingPeriodError(Exception):
    pass


class OverlappingWorkingPeriodError(Exception):
    pass


class BlockedExceptionConflictError(Exception):
    pass


def get_working_periods(session: Session, provider_id: int, day_of_week: int) -> list[WorkingPeriod]:
    return (
        session.query(WorkingPeriod)
        .filter(WorkingPeriod.provider_id == provider_id, WorkingPeriod.day_of_week == day_of_week)
        .all()
    )


def add_working_period(
    session: Session, *, provider_id: int, day_of_week: int, start_time: time, end_time: time
) -> WorkingPeriod:
    if not is_valid_period(start_time, end_time):
        raise InvalidWorkingPeriodError("start_time must be before end_time")

    existing = get_working_periods(session, provider_id, day_of_week)
    existing_data = [
        WorkingPeriodData(day_of_week=p.day_of_week, start_time=p.start_time, end_time=p.end_time)
        for p in existing
    ]
    if period_overlaps_existing(start_time, end_time, existing_data):
        raise OverlappingWorkingPeriodError("overlaps an existing working period for that day")

    period = WorkingPeriod(
        provider_id=provider_id, day_of_week=day_of_week, start_time=start_time, end_time=end_time
    )
    session.add(period)
    session.commit()
    return period


def get_exceptions(session: Session, provider_id: int, for_date: date) -> list[ScheduleException]:
    return (
        session.query(ScheduleException)
        .filter(ScheduleException.provider_id == provider_id, ScheduleException.date == for_date)
        .all()
    )


def add_exception(
    session: Session,
    *,
    provider_id: int,
    for_date: date,
    start_time: time,
    end_time: time,
    kind: str,
) -> ScheduleException:
    if kind == "BLOCKED":
        rows = (
            session.query(Appointment.start_time, Appointment.end_time, Appointment.status)
            .filter(Appointment.provider_id == provider_id)
            .all()
        )
        # Filter to for_date in Asia/Amman (BR-014) in Python -- small dataset,
        # avoids fragile per-dialect timezone-cast SQL.
        appointment_ranges = [
            AppointmentRange(start=r[0], end=r[1], status=r[2])
            for r in rows
            if r[0].astimezone(AMMAN_TZ).date() == for_date
        ]

        exception_start = datetime.combine(for_date, start_time, tzinfo=AMMAN_TZ)
        exception_end = datetime.combine(for_date, end_time, tzinfo=AMMAN_TZ)
        if exception_conflicts_with_appointments(exception_start, exception_end, appointment_ranges):
            raise BlockedExceptionConflictError(
                f"BLOCKED range {start_time}-{end_time} on {for_date} conflicts with an existing appointment"
            )

    exception = ScheduleException(
        provider_id=provider_id, date=for_date, start_time=start_time, end_time=end_time, kind=kind
    )
    session.add(exception)
    session.commit()
    return exception
