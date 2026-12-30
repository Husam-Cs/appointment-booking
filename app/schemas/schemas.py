"""Pydantic request/response shapes for every router. One file: the
project is one medium-complexity domain, so splitting per router would
just add imports without adding clarity."""
from datetime import date, datetime, time

from pydantic import BaseModel, Field


# --- auth (REQ-001/002/011) ---

class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str
    role: str = Field(pattern="^(CUSTOMER|PROVIDER)$")
    bio: str | None = None


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    is_active: bool
    bio: str | None = None

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# --- services (REQ-003/004/012/019) ---

class ServiceCreate(BaseModel):
    name: str
    duration_minutes: int
    description: str | None = None


class ServiceOut(BaseModel):
    id: int
    provider_id: int
    name: str
    is_active: bool
    duration_minutes: int
    description: str | None = None

    model_config = {"from_attributes": True}


# --- schedule (REQ-013/014) ---

class WorkingPeriodCreate(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time


class WorkingPeriodOut(BaseModel):
    id: int
    day_of_week: int
    start_time: time
    end_time: time

    model_config = {"from_attributes": True}


class ExceptionCreate(BaseModel):
    date: date
    start_time: time
    end_time: time
    kind: str = Field(pattern="^(BLOCKED|ADDED)$")


class ExceptionOut(BaseModel):
    id: int
    date: date
    start_time: time
    end_time: time
    kind: str

    model_config = {"from_attributes": True}


# --- appointments (REQ-005/006/007/008/009/010/015/016/020) ---

class SlotOut(BaseModel):
    start_time: datetime
    end_time: datetime


class BookRequest(BaseModel):
    service_id: int
    start_time: datetime


class AppointmentOut(BaseModel):
    id: int
    customer_id: int
    provider_id: int
    service_id: int
    start_time: datetime
    end_time: datetime
    status: str

    model_config = {"from_attributes": True}


class RescheduleRequest(BaseModel):
    start_time: datetime


class StatusUpdateRequest(BaseModel):
    status: str
