"""JWT issuing/verification for REQ-002 login.

shortcut: JWT_SECRET falls back to a fixed dev value so the app runs
out of the box for the course demo; set the JWT_SECRET env var for
any real deployment.
"""
import os
import time

import jwt

JWT_SECRET = os.environ.get("JWT_SECRET", "se430-dev-secret-change-me-before-any-real-deployment")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_SECONDS = 60 * 60  # 1 hour


class InvalidTokenError(Exception):
    pass


def create_access_token(user_id: int, role: str) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + ACCESS_TOKEN_EXPIRE_SECONDS,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Returns {"user_id": int, "role": str}; raises InvalidTokenError on
    a bad signature, malformed token, or an expired one."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    return {"user_id": int(payload["sub"]), "role": payload["role"]}
