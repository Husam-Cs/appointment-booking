"""Service-catalog guard rules (BR-009)."""
from app.services.slot_service import AppointmentRange, ACTIVE_STATUSES


def can_deactivate_service(appointments_for_service: list[AppointmentRange]) -> bool:
    """BR-009: a service may be deactivated only if it has no future,
    non-cancelled (active) appointments."""
    return not any(a.status in ACTIVE_STATUSES for a in appointments_for_service)


def is_valid_service_definition(name: str, duration_minutes: int) -> bool:
    """REQ-012 EP: a service needs a non-empty name and a positive
    duration."""
    return bool(name.strip()) and duration_minutes > 0
