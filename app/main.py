"""FastAPI entrypoint. One unified exception_handler per domain error
class, instead of each router repeating try/except -> HTTPException
for errors that bubble up without one (keeps routers focused on the
happy path; the few routers that still catch locally do so because
they need a context-specific message)."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.repositories.appointment_repository import (
    AppointmentNotModifiableError,
    InvalidStatusTransitionError,
    SlotConflictError,
)
from app.repositories.schedule_repository import (
    BlockedExceptionConflictError,
    InvalidWorkingPeriodError,
    OverlappingWorkingPeriodError,
)
from app.repositories.service_repository import InvalidServiceDefinitionError, ServiceHasActiveAppointmentsError
from app.repositories.user_repository import EmailAlreadyRegisteredError, WeakPasswordError
from app.auth.service import InvalidCredentialsError
from app.routers import admin, appointments, auth, schedule, services, web

app = FastAPI(title="SE430 Appointment Booking System")

app.include_router(auth.router)
app.include_router(services.router)
app.include_router(schedule.router)
app.include_router(appointments.router)
app.include_router(admin.router)
app.include_router(web.router)


def _error_response(status_code: int):
    def handler(_request: Request, exc: Exception):
        return JSONResponse(status_code=status_code, content={"detail": str(exc)})

    return handler


app.add_exception_handler(EmailAlreadyRegisteredError, _error_response(409))
app.add_exception_handler(WeakPasswordError, _error_response(422))
app.add_exception_handler(InvalidCredentialsError, _error_response(401))
app.add_exception_handler(InvalidServiceDefinitionError, _error_response(400))
app.add_exception_handler(ServiceHasActiveAppointmentsError, _error_response(409))
app.add_exception_handler(InvalidWorkingPeriodError, _error_response(400))
app.add_exception_handler(OverlappingWorkingPeriodError, _error_response(409))
app.add_exception_handler(BlockedExceptionConflictError, _error_response(409))
app.add_exception_handler(SlotConflictError, _error_response(409))
app.add_exception_handler(AppointmentNotModifiableError, _error_response(409))
app.add_exception_handler(InvalidStatusTransitionError, _error_response(409))


@app.get("/health")
def health():
    return {"status": "ok"}
