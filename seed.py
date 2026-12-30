"""Seed the two approved demo accounts (doc Section 19). Idempotent:
re-running it just reports that an account already exists instead of
failing. Creates tables first if they don't exist yet."""
import os

from app.db import SessionLocal, engine
from app.models.models import Base
from app.repositories.user_repository import EmailAlreadyRegisteredError, create_user


def _demo_accounts():
    customer_password = os.environ.get("DEMO_CUSTOMER_PASSWORD")
    admin_password = os.environ.get("DEMO_ADMIN_PASSWORD")
    if not customer_password or not admin_password:
        raise RuntimeError(
            "set DEMO_CUSTOMER_PASSWORD and DEMO_ADMIN_PASSWORD env vars before running seed.py"
        )
    return [
        {"email": "user.test@gmail.com", "password": customer_password, "name": "Demo Customer", "role": "CUSTOMER"},
        {"email": "alzoubi158032@gmail.com", "password": admin_password, "name": "Demo Admin", "role": "ADMIN"},
    ]


def run():
    DEMO_ACCOUNTS = _demo_accounts()
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        for account in DEMO_ACCOUNTS:
            try:
                create_user(session, **account)
                print(f"created {account['email']} ({account['role']})")
            except EmailAlreadyRegisteredError:
                print(f"{account['email']} already exists, skipping")
    finally:
        session.close()


if __name__ == "__main__":
    run()
