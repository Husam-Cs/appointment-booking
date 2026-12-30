"""FastAPI wiring: DB session per request, current-user resolution from
the bearer token, and a require_role(...) guard for BR-007-style
authorization checks at the router layer."""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth.jwt import InvalidTokenError, decode_access_token
from app.db import SessionLocal
from app.models.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    try:
        payload = decode_access_token(token)
    except InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or expired token")

    user = db.get(User, payload["user_id"])
    if user is None or not user.is_active:  # BR-010: deactivated blocks access, not just login
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="account not active")
    return user


def require_role(*roles: str):
    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="not authorized")
        return user

    return _check
