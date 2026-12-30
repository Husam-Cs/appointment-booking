"""REQ-013 (working hours), REQ-014 (availability exceptions) --
provider-only, own schedule."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db, require_role
from app.models.models import User
from app.repositories.schedule_repository import add_exception, add_working_period
from app.schemas.schemas import ExceptionCreate, ExceptionOut, WorkingPeriodCreate, WorkingPeriodOut

router = APIRouter(prefix="/schedule", tags=["schedule"])


@router.post("/working-periods", response_model=WorkingPeriodOut, status_code=201)
def create_working_period(
    payload: WorkingPeriodCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("PROVIDER")),
):
    return add_working_period(
        db,
        provider_id=current_user.id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
    )


@router.post("/exceptions", response_model=ExceptionOut, status_code=201)
def create_exception(
    payload: ExceptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("PROVIDER")),
):
    return add_exception(
        db,
        provider_id=current_user.id,
        for_date=payload.date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        kind=payload.kind,
    )
