"""Ownership/role authorization (BR-007)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    id: int
    role: str  # "CUSTOMER", "PROVIDER", "ADMIN"


@dataclass(frozen=True)
class Appointment:
    id: int
    customer_id: int
    provider_id: int


def can_view_appointment(user: User, appointment: Appointment) -> bool:
    """BR-007: the owning customer, the owning provider, or any admin."""
    if user.role == "ADMIN":
        return True
    if user.role == "CUSTOMER":
        return user.id == appointment.customer_id
    if user.role == "PROVIDER":
        return user.id == appointment.provider_id
    return False


def can_modify_appointment(user: User, appointment: Appointment) -> bool:
    """Cancel/reschedule (customer, own appointment) and status updates
    (provider, own appointment) share this ownership rule; admin never
    modifies appointments directly in Phase 1 (view/monitor only, REQ-020)."""
    if user.role == "CUSTOMER":
        return user.id == appointment.customer_id
    if user.role == "PROVIDER":
        return user.id == appointment.provider_id
    return False
