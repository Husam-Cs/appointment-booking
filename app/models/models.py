"""SQLAlchemy models for the Postgres-backed layer.

Appointment.time_range is a DB-generated TSTZRANGE column, and the
table carries a real EXCLUDE constraint (via btree_gist) that rejects
two active (PENDING/CONFIRMED) appointments for the same provider
with overlapping ranges -- this is the DB-level safety net documented
for BR-002, backing the app-level is_slot_available() pre-check.
"""
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Time,
    text,
)
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.schema import Computed
from sqlalchemy.dialects.postgresql import ExcludeConstraint, TSTZRANGE

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    password_salt = Column(String, nullable=False)
    role = Column(String, nullable=False)  # CUSTOMER / PROVIDER / ADMIN
    name = Column(String, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)  # BR-010
    bio = Column(String, nullable=True)  # provider profile (REQ-004/011)
    department = Column(String, nullable=False, default="Other", server_default="Other")  # groups the catalog (REQ-003)


class Service(Base):
    __tablename__ = "services"

    id = Column(Integer, primary_key=True)
    provider_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    duration_minutes = Column(Integer, nullable=False)  # REQ-012
    description = Column(String, nullable=True)  # REQ-012

    provider = relationship("User")


class WorkingPeriod(Base):
    __tablename__ = "working_periods"

    id = Column(Integer, primary_key=True)
    provider_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    day_of_week = Column(Integer, nullable=False)  # 0=Mon .. 6=Sun
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)


class ScheduleException(Base):
    __tablename__ = "schedule_exceptions"

    id = Column(Integer, primary_key=True)
    provider_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    date = Column(Date, nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    kind = Column(String, nullable=False)  # BLOCKED / ADDED


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    provider_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=False)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, default="PENDING")
    time_range = Column(
        TSTZRANGE,
        Computed("tstzrange(start_time, end_time, '[)')", persisted=True),
    )

    customer = relationship("User", foreign_keys=[customer_id])
    provider = relationship("User", foreign_keys=[provider_id])
    service = relationship("Service")

    __table_args__ = (
        ExcludeConstraint(
            ("provider_id", "="),
            ("time_range", "&&"),
            using="gist",
            where=text("status IN ('PENDING', 'CONFIRMED')"),
            name="no_overlapping_active_appointments",
        ),
    )
