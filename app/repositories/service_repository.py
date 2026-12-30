"""REQ-012/019: service catalog persistence. EP validity (catalog_service)
and the BR-009 deactivation guard are checked here before writing."""
from sqlalchemy.orm import Session

from app.models.models import Appointment, Service
from app.services.catalog_service import can_deactivate_service, is_valid_service_definition
from app.services.slot_service import AppointmentRange


class InvalidServiceDefinitionError(Exception):
    pass


class ServiceHasActiveAppointmentsError(Exception):
    pass


def create_service(
    session: Session, *, provider_id: int, name: str, duration_minutes: int, description: str | None = None
) -> Service:
    if not is_valid_service_definition(name, duration_minutes):
        raise InvalidServiceDefinitionError("name must be non-empty and duration must be positive")

    service = Service(
        provider_id=provider_id,
        name=name,
        duration_minutes=duration_minutes,
        description=description,
        is_active=True,
    )
    session.add(service)
    session.commit()
    return service


def list_active_services(session: Session) -> list[Service]:
    """REQ-003."""
    return session.query(Service).filter(Service.is_active.is_(True)).all()


def deactivate_service(session: Session, service_id: int) -> Service:
    """REQ-012/REQ-019 -- same BR-009 rule for both the owning provider
    and an admin acting on oversight."""
    service = session.get(Service, service_id)
    if service is None:
        raise ValueError(f"no service with id {service_id}")

    rows = (
        session.query(Appointment.start_time, Appointment.end_time, Appointment.status)
        .filter(Appointment.service_id == service_id)
        .all()
    )
    ranges = [AppointmentRange(start=r[0], end=r[1], status=r[2]) for r in rows]
    if not can_deactivate_service(ranges):
        raise ServiceHasActiveAppointmentsError(
            f"service {service_id} has future non-cancelled appointments"
        )

    service.is_active = False
    session.commit()
    return service
