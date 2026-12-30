"""REQ-017 (customer accounts), REQ-018 (provider accounts) -- admin only."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db, require_role
from app.models.models import User
from app.repositories.user_repository import set_user_active
from app.schemas.schemas import UserOut

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/users/{user_id}/activate", response_model=UserOut)
def activate_user(user_id: int, db: Session = Depends(get_db), _admin: User = Depends(require_role("ADMIN"))):
    try:
        return set_user_active(db, user_id, is_active=True)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/users/{user_id}/deactivate", response_model=UserOut)
def deactivate_user(user_id: int, db: Session = Depends(get_db), _admin: User = Depends(require_role("ADMIN"))):
    try:
        return set_user_active(db, user_id, is_active=False)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
