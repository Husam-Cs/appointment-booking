"""REQ-001/002/011: registration (customer or provider) and login."""
from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db
from app.auth.service import login
from app.repositories.user_repository import create_user
from app.schemas.schemas import RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    user = create_user(
        db, email=payload.email, password=payload.password, name=payload.name, role=payload.role
    )
    if payload.bio is not None:
        user.bio = payload.bio
        db.commit()
    return user


@router.post("/login", response_model=TokenResponse)
def login_route(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    token = login(db, form_data.username, form_data.password)
    return TokenResponse(access_token=token)
