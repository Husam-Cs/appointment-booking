"""Seed the demo accounts and a sample provider catalog. Idempotent:
re-running it just reports that an account already exists instead of
failing. Creates tables first if they don't exist yet."""
import os
from datetime import time

from sqlalchemy import text

from app.db import SessionLocal, engine
from app.models.models import Base
from app.repositories.schedule_repository import add_working_period
from app.repositories.service_repository import create_service
from app.repositories.user_repository import EmailAlreadyRegisteredError, create_user

# email name, name, department, bio, working days (0=Monday .. 6=Sunday), hours, services (name, minutes, description)
PROVIDERS = [
    ("lina.haddad", "Dr. Lina Haddad", "Medical", "Family doctor, 12 years of practice", (6, 0, 1, 2), (9, 14),
     [("General checkup", 30, "Routine visit and advice"), ("Follow-up visit", 15, "Review of results or treatment")]),
    ("omar.nasser", "Dr. Omar Nasser", "Medical", "Heart specialist", (0, 2, 3), (10, 16),
     [("Heart consultation", 45, "First visit with ECG review")]),
    ("rana.saleh", "Dr. Rana Saleh", "Dental", "Dentist for adults and children", (6, 0, 1, 2, 3), (9, 15),
     [("Dental checkup", 30, "Exam and cleaning plan"), ("Teeth cleaning", 45, "Scaling and polishing")]),
    ("maya.khoury", "Maya Khoury", "Beauty", "Hair stylist", (5, 6, 0, 1), (11, 18),
     [("Haircut", 30, "Cut and quick styling"), ("Hair coloring", 90, "Full color with consultation")]),
    ("tariq.odeh", "Tariq Odeh", "Education", "Mathematics tutor, school and university", (6, 1, 3), (15, 20),
     [("Calculus tutoring", 60, "One-to-one session")]),
    ("sami.barakat", "Sami Barakat", "IT support", "Computers and home networks", (6, 0, 1, 2, 3), (9, 17),
     [("Laptop diagnosis", 30, "Find the fault and quote a fix"), ("Network setup", 60, "Router and Wi-Fi configuration")]),
    ("huda.mansour", "Huda Mansour", "Legal", "Lawyer, contracts and property", (0, 1, 2), (10, 15),
     [("Legal consultation", 45, "Discuss your case and options")]),
]


def _demo_passwords():
    customer_password = os.environ.get("DEMO_CUSTOMER_PASSWORD")
    admin_password = os.environ.get("DEMO_ADMIN_PASSWORD")
    if not customer_password or not admin_password:
        raise RuntimeError(
            "set DEMO_CUSTOMER_PASSWORD and DEMO_ADMIN_PASSWORD env vars before running seed.py"
        )
    return customer_password, admin_password


def _add_account(session, **account):
    try:
        user = create_user(session, **account)
    except EmailAlreadyRegisteredError:
        print(f"{account['email']} already exists, skipping")
        return None
    print(f"created {account['email']} ({account['role']})")
    return user


def run():
    customer_password, admin_password = _demo_passwords()
    Base.metadata.create_all(engine)
    with engine.begin() as connection:  # databases created before departments existed
        connection.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS department VARCHAR NOT NULL DEFAULT 'Other'"))
    session = SessionLocal()
    try:
        _add_account(session, email="user.test@gmail.com", password=customer_password, name="Demo Customer", role="CUSTOMER")
        _add_account(session, email="alzoubi158032@gmail.com", password=admin_password, name="Demo Admin", role="ADMIN")
        for login, name, department, bio, days, (start, end), services in PROVIDERS:
            # sample providers share the demo customer password
            user = _add_account(session, email=f"{login}@example.com", password=customer_password, name=name, role="PROVIDER")
            if user is None:
                continue
            user.department, user.bio = department, bio
            session.commit()
            for service, minutes, description in services:
                create_service(session, provider_id=user.id, name=service, duration_minutes=minutes, description=description)
            for day in days:
                add_working_period(session, provider_id=user.id, day_of_week=day, start_time=time(start), end_time=time(end))
    finally:
        session.close()


if __name__ == "__main__":
    run()
