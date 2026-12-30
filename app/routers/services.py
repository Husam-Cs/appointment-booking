"""REQ-003 (browse), REQ-004 (provider profile), REQ-012 (create/manage
own service), REQ-019 (admin oversight deactivation)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db, require_role
from app.models.models import Service, User
from app.repositories.service_repository import create_service, deactivate_service, list_active_services
from app.services.listing_service import is_provider_profile_viewable
from app.schemas.schemas import ServiceCreate, ServiceOut, UserOut

router = APIRouter(tags=["services"])


@router.get("/services", response_model=list[ServiceOut])
def browse_services(db: Session = Depends(get_db)):
    """REQ-003: public -- no login required."""
    return list_active_services(db)


@router.get("/providers/{provider_id}", response_model=UserOut)
def view_provider_profile(provider_id: int, db: Session = Depends(get_db)):
    """REQ-004: public -- no login required."""
    provider = db.get(User, provider_id)
    if provider is None or provider.role != "PROVIDER" or not is_provider_profile_viewable(provider.is_active):
        raise HTTPException(status_code=404, detail="provider not found")
    return provider


@router.post("/services", response_model=ServiceOut, status_code=201)
def add_service(
    payload: ServiceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("PROVIDER")),
):
    """REQ-012."""
    return create_service(
        db,
        provider_id=current_user.id,
        name=payload.name,
        duration_minutes=payload.duration_minutes,
        description=payload.description,
    )


@router.delete("/services/{service_id}", response_model=ServiceOut)
def remove_service(
    service_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("PROVIDER", "ADMIN")),
):
    """REQ-012 (own service) / REQ-019 (admin, any service) -- same
    BR-009 guard applies either way."""
    service = db.get(Service, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="service not found")
    if current_user.role == "PROVIDER" and service.provider_id != current_user.id:
        raise HTTPException(status_code=403, detail="not your service")
    # ADMIN reaches here freely: require_role("PROVIDER", "ADMIN") already
    # filtered the role, and can_oversee_catalog("ADMIN") is always True --
    # that guard is exercised directly in test_admin_service.py instead.

    return deactivate_service(db, service_id)
