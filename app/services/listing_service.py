"""Pure filter/sort logic for the browse and history requirements:
REQ-003 (Browse Services), REQ-004 (View Provider Profile),
REQ-010 (View Booking History), REQ-015 (View Upcoming Appointments)."""
from dataclasses import dataclass
from datetime import datetime

ACTIVE_STATUSES = {"PENDING", "CONFIRMED"}
DEPARTMENTS = ("Medical", "Dental", "Beauty", "Education", "IT support", "Legal", "Other")


@dataclass(frozen=True)
class ServiceListing:
    id: int
    is_active: bool


@dataclass(frozen=True)
class AppointmentRecord:
    id: int
    customer_id: int
    provider_id: int
    start_time: datetime
    status: str


def list_active_services(services: list[ServiceListing]) -> list[ServiceListing]:
    """REQ-003: a guest/customer only ever browses active services."""
    return [s for s in services if s.is_active]


def clean_department(name: str) -> str:
    """REQ-011: unknown departments are filed under "Other"."""
    return name if name in DEPARTMENTS else "Other"


def is_provider_profile_viewable(provider_is_active: bool) -> bool:
    """REQ-004: a deactivated provider's profile is not shown."""
    return provider_is_active


def booking_history(appointments: list[AppointmentRecord], customer_id: int) -> list[AppointmentRecord]:
    """REQ-010: every appointment (past or present) for that customer,
    most recent first."""
    mine = [a for a in appointments if a.customer_id == customer_id]
    return sorted(mine, key=lambda a: a.start_time, reverse=True)


def upcoming_appointments(
    appointments: list[AppointmentRecord], provider_id: int, now: datetime
) -> list[AppointmentRecord]:
    """REQ-015: a provider's future, still-active appointments, soonest
    first."""
    mine = [
        a
        for a in appointments
        if a.provider_id == provider_id and a.start_time > now and a.status in ACTIVE_STATUSES
    ]
    return sorted(mine, key=lambda a: a.start_time)
