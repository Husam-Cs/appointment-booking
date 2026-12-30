"""Every row of the report tables (X-1..X-4) as executable code.

Each case returns the *actual* output as text; test_report_cases.py compares it
with the expected output written from the requirement. The PDF is generated from
this same list, so no result in it is typed by hand.
"""
from datetime import datetime, time, timedelta, timezone

from fastapi.testclient import TestClient

from app.auth.jwt import InvalidTokenError, JWT_SECRET, create_access_token, decode_access_token
from app.main import app
from app.models.models import Appointment, Service, User
from app.repositories.appointment_repository import reserve_slot_atomically
from app.repositories.user_repository import create_user
from app.services import (
    admin_service, auth_service, authorization_service as authz, cancellation_service,
    catalog_service, lead_time_service, lifecycle_service, listing_service as listing,
    slot_service as slots, status_service,
)
from tests.dates import day

PW = "Passw0rd1"
NOW = datetime(2030, 1, 7, 12, 0, tzinfo=timezone.utc)
CASES = []  # (case_id, condition, input, expected, function)


def case(case_id, condition, input_, expected):
    def register(fn):
        CASES.append((case_id, condition, input_, expected, fn))
        return fn
    return register


def at(offset, hhmm):
    return f"{day(offset)}T{hhmm}:00+03:00"


def joined(*values):
    return ", ".join(str(v) for v in values)


class World:
    """A fresh database plus short helpers to build the Given part of a case."""

    def __init__(self, db):
        self.db = db
        self.client = TestClient(app)

    def user(self, email, role="CUSTOMER", password=PW, active=True):
        user = create_user(self.db, email=email, password=password, name=email.split("@")[0], role=role)
        if not active:
            user.is_active = False
            self.db.commit()
        return user

    def call(self, method, url, who=None, **kwargs):
        headers = {"Authorization": f"Bearer {create_access_token(who.id, who.role)}"} if who else {}
        return self.client.request(method, url, headers=headers, **kwargs)

    def register(self, email, password=PW, role="CUSTOMER", **extra):
        return self.call("POST", "/auth/register",
                         json={"email": email, "password": password, "name": "N", "role": role, **extra})

    def login(self, email, password=PW):
        return self.call("POST", "/auth/login", data={"username": email, "password": password})

    def shop(self, duration=30, hours=("09:00", "17:00"), weekday=0):
        """A provider with one service and, unless hours is None, one working period."""
        provider = self.user("prov@test.com", "PROVIDER")
        service = Service(provider_id=provider.id, name="Haircut", duration_minutes=duration, is_active=True)
        self.db.add(service)
        self.db.commit()
        if hours:
            self.add_hours(provider, *hours, weekday=weekday)
        return provider, service

    def add_hours(self, provider, start, end, weekday=0):
        return self.call("POST", "/schedule/working-periods", provider,
                         json={"day_of_week": weekday, "start_time": start, "end_time": end})

    def block(self, provider, start, end, kind="BLOCKED", offset=0):
        return self.call("POST", "/schedule/exceptions", provider,
                         json={"date": day(offset), "start_time": start, "end_time": end, "kind": kind})

    def slot_starts(self, service, offset=0):
        rows = self.call("GET", f"/appointments/slots?service_id={service.id}&for_date={day(offset)}").json()
        return [r["start_time"][11:16] for r in rows]

    def appt(self, customer, service, start, status="PENDING", minutes=30):
        if isinstance(start, str):
            start = datetime.fromisoformat(start)
        row = reserve_slot_atomically(self.db, customer_id=customer.id, provider_id=service.provider_id,
                                      service_id=service.id, start_time=start,
                                      end_time=start + timedelta(minutes=minutes))
        row.status = status
        self.db.commit()
        return row

    def book(self, customer, service, start):
        return self.call("POST", "/appointments", customer, json={"service_id": service.id, "start_time": start})

    def set_status(self, provider, appt, status):
        return self.call("POST", f"/appointments/{appt.id}/status", provider, json={"status": status})


def soon(**delta):
    return datetime.now(timezone.utc) + timedelta(**delta)


def show(response, *fields):
    """'201 role=CUSTOMER' on success, the bare status code on failure."""
    if response.status_code >= 400 or not fields:
        return str(response.status_code)
    body = response.json()
    return " ".join([str(response.status_code)] + [f"{f}={body[f]}" for f in fields])


# ---------------- REQ-001 Customer Registration ----------------
@case("EP-001-1", "Unique email, strong password", "user.test@gmail.com / Secure123", "201 role=CUSTOMER")
def _(w): return show(w.register("user.test@gmail.com", "Secure123"), "role")

@case("EP-001-2", "Duplicate email, different case", "USER.TEST@GMAIL.COM", "409")
def _(w):
    w.user("user.test@gmail.com")
    return show(w.register("USER.TEST@GMAIL.COM"))

@case("EP-001-3", "Password without a digit", "abcdefgh", "422")
def _(w): return show(w.register("a@test.com", "abcdefgh"))

@case("EP-001-4", "Password without a letter", "12345678", "422")
def _(w): return show(w.register("a@test.com", "12345678"))

@case("BVA-001-1", "Password length 7 (below minimum)", "Abcde12", "422")
def _(w): return show(w.register("a@test.com", "Abcde12"))

@case("BVA-001-2", "Password length 8 (minimum)", "Abcdef12", "201")
def _(w): return show(w.register("a@test.com", "Abcdef12"))

@case("ST-001-1", "create_user success path", "a@test.com / Passw0rd1", "password stored hashed: True")
def _(w):
    user = w.user("a@test.com")
    return f"password stored hashed: {user.password_hash != PW and len(user.password_hash) == 64}"

@case("ST-001-2", "create_user duplicate path", "same email twice", "201, 409")
def _(w): return joined(show(w.register("a@test.com")), show(w.register("a@test.com")))

@case("BR-001-1", "Each is_strong_password branch", "Ab1 / abcdefgh / 12345678 / Abcdef12", "False, False, False, True")
def _(w): return joined(*map(auth_service.is_strong_password, ["Ab1", "abcdefgh", "12345678", "Abcdef12"]))

@case("BR-001-2", "Email availability, both outcomes", "new@x.com / A@X.com vs {a@x.com}", "True, False")
def _(w): return joined(*(auth_service.is_email_available(e, {"a@x.com"}) for e in ["new@x.com", "A@X.com"]))


# ---------------- REQ-002 Login ----------------
@case("EP-002-1", "Active user, correct password", "a@test.com / Passw0rd1", "200 token_type=bearer")
def _(w):
    w.user("a@test.com")
    return show(w.login("a@test.com"), "token_type")

@case("EP-002-2", "Wrong password", "Wrong1234", "401")
def _(w):
    w.user("a@test.com")
    return show(w.login("a@test.com", "Wrong1234"))

@case("EP-002-3", "Unknown email", "nobody@test.com", "401")
def _(w): return show(w.login("nobody@test.com"))

@case("EP-002-4", "Deactivated account (BR-010)", "correct password", "401")
def _(w):
    w.user("a@test.com", active=False)
    return show(w.login("a@test.com"))

def _decode(token):
    try:
        return f"accepted, role={decode_access_token(token)['role']}"
    except InvalidTokenError:
        return "InvalidTokenError"

def _token(exp_offset, secret=JWT_SECRET):
    import jwt
    now = int(datetime.now().timestamp())
    return jwt.encode({"sub": "1", "role": "CUSTOMER", "exp": now + exp_offset}, secret, algorithm="HS256")

@case("BVA-002-1", "Token just expired", "exp = now - 1 s", "InvalidTokenError")
def _(w): return _decode(_token(-1))

@case("BVA-002-2", "Token about to expire", "exp = now + 2 s", "accepted, role=CUSTOMER")
def _(w): return _decode(_token(2))

@case("ST-002-1", "Issue and decode a token", "user_id=1, role=CUSTOMER", "accepted, role=CUSTOMER")
def _(w): return _decode(create_access_token(1, "CUSTOMER"))

@case("ST-002-2", "Token signed with another key", "wrong secret", "InvalidTokenError")
def _(w): return _decode(_token(60, "another-secret-key-of-32-bytes-long!"))

@case("BR-002-1", "authenticate branches", "active+right / active+wrong / inactive+right", "True, False, False")
def _(w):
    digest, salt = auth_service.hash_password(PW)
    return joined(*(auth_service.authenticate(p, digest, salt, a)
                    for p, a in [(PW, True), ("bad", True), (PW, False)]))

@case("BR-002-2", "get_current_user active check", "token before and after deactivation", "200, 401")
def _(w):
    user = w.user("a@test.com")
    before = w.call("GET", "/appointments/history/mine", user)
    user.is_active = False
    w.db.commit()
    return joined(show(before), show(w.call("GET", "/appointments/history/mine", user)))


# ---------------- REQ-003 Browse Services ----------------
def _catalog(w, *active_flags):
    provider = w.user("prov@test.com", "PROVIDER")
    for flag in active_flags:
        w.db.add(Service(provider_id=provider.id, name="S", duration_minutes=30, is_active=flag))
    w.db.commit()
    response = w.call("GET", "/services")
    return f"{response.status_code} items={len(response.json())}"

@case("EP-003-1", "Active and inactive services", "[active, inactive]", "200 items=1")
def _(w): return _catalog(w, True, False)

@case("EP-003-2", "Only inactive services", "[inactive]", "200 items=0")
def _(w): return _catalog(w, False)

@case("EP-003-3", "Guest without token", "no Authorization header", "200 items=1")
def _(w): return _catalog(w, True)

@case("BVA-003-1", "0 active services", "count = 0", "200 items=0")
def _(w): return _catalog(w)

@case("BVA-003-2", "1 active service", "count = 1", "200 items=1")
def _(w): return _catalog(w, True)

@case("ST-003-1", "list_active_services", "ids 1 (active), 2 (inactive)", "[1]")
def _(w): return str([s.id for s in listing.list_active_services(
    [listing.ServiceListing(1, True), listing.ServiceListing(2, False)])])

@case("ST-003-2", "Web catalog page", "GET /", "200, service shown: True")
def _(w):
    w.shop()
    page = w.client.get("/")
    return f"{page.status_code}, service shown: {'Haircut' in page.text}"

@case("BR-003-1", "is_active filter, both outcomes", "True / False", "1, 0")
def _(w): return joined(*(len(listing.list_active_services([listing.ServiceListing(1, f)])) for f in (True, False)))


# ---------------- REQ-004 Provider Profile ----------------
def _page(w, provider_id):
    return w.client.get(f"/provider-profile/{provider_id}")

@case("EP-004-1", "Active provider", "GET /provider-profile/{id}", "200, services and hours shown: True")
def _(w):
    provider, _s = w.shop()
    page = _page(w, provider.id)
    return f"{page.status_code}, services and hours shown: {'Haircut' in page.text and '09:00' in page.text}"

@case("EP-004-2", "Deactivated provider", "API and web page", "404, provider not found")
def _(w):
    provider = w.user("prov@test.com", "PROVIDER", active=False)
    web = "provider not found" if "error=provider" in str(_page(w, provider.id).url) else "profile shown"
    return joined(show(w.call("GET", f"/providers/{provider.id}")), web)

@case("EP-004-3", "Non-existent provider", "id = 99999", "404")
def _(w): return show(w.call("GET", "/providers/99999"))

@case("BVA-004-1", "Provider with 0 working periods", "periods = []", "200, empty-hours message: True")
def _(w):
    provider, _s = w.shop(hours=None)
    page = _page(w, provider.id)
    return f"{page.status_code}, empty-hours message: {'No working hours defined yet' in page.text}"

@case("BVA-004-2", "Provider with 1 working period", "Mon 09:00-17:00", "200, empty-hours message: False")
def _(w):
    provider, _s = w.shop()
    page = _page(w, provider.id)
    return f"{page.status_code}, empty-hours message: {'No working hours defined yet' in page.text}"

@case("ST-004-1", "Profile API success path", "active provider id", "200 role=PROVIDER")
def _(w):
    provider, _s = w.shop()
    return show(w.call("GET", f"/providers/{provider.id}"), "role")

@case("ST-004-2", "Guard: id belongs to a customer", "customer id", "404")
def _(w): return show(w.call("GET", f"/providers/{w.user('c@test.com').id}"))

@case("BR-004-1", "Profile guard branches", "active / inactive provider", "True, False")
def _(w): return joined(*map(listing.is_provider_profile_viewable, [True, False]))


# ---------------- REQ-005 Search Slots ----------------
@case("EP-005-1", "Free working period", "09:00-11:00, 30 min", "09:00, 09:30, 10:00, 10:30")
def _(w):
    _p, service = w.shop(hours=("09:00", "11:00"))
    return joined(*w.slot_starts(service))

@case("EP-005-2", "One slot already booked", "10:00 booked", "09:00, 09:30, 10:30")
def _(w):
    _p, service = w.shop(hours=("09:00", "11:00"))
    w.appt(w.user("c@test.com"), service, at(0, "10:00"))
    return joined(*w.slot_starts(service))

@case("EP-005-3", "BLOCKED exception", "block 10:00-11:00", "09:00, 09:30")
def _(w):
    provider, service = w.shop(hours=("09:00", "11:00"))
    w.block(provider, "10:00", "11:00")
    return joined(*w.slot_starts(service))

@case("EP-005-4", "ADDED exception", "add 17:00-18:00 to 09:00-10:00", "09:00, 09:30, 17:00, 17:30")
def _(w):
    provider, service = w.shop(hours=("09:00", "10:00"))
    w.block(provider, "17:00", "18:00", kind="ADDED")
    return joined(*w.slot_starts(service))

@case("BVA-005-1", "Window not divisible by duration", "90 min window, 40 min service", "09:00, 09:40")
def _(w):
    _p, service = w.shop(duration=40, hours=("09:00", "10:30"))
    return joined(*w.slot_starts(service))

@case("BVA-005-2", "No working period that day", "periods = []", "0 slots")
def _(w):
    _p, service = w.shop(hours=None)
    return f"{len(w.slot_starts(service))} slots"

@case("ST-005-1", "generate_available_slots", "09:00-10:00, 30 min", "2 slots")
def _(w):
    date_ = datetime.fromisoformat(day(0)).date()
    period = slots.WorkingPeriod(0, time(9), time(10))
    return f"{len(slots.generate_available_slots(date_, 30, [period], [], []))} slots"

@case("ST-005-2", "Missing service guard", "service_id = 99999", "404")
def _(w): return show(w.call("GET", f"/appointments/slots?service_id=99999&for_date={day(0)}"))

@case("BR-005-1", "is_slot_available outcomes", "free / outside / blocked / booked", "True, False, False, False")
def _(w):
    start = datetime.fromisoformat(at(0, "09:00"))
    end = start + timedelta(minutes=30)
    period = slots.WorkingPeriod(0, time(9), time(10))
    block = slots.Exception_(start.date(), time(9), time(10), "BLOCKED")
    booked = slots.AppointmentRange(start, end, "PENDING")
    return joined(*(slots.is_slot_available(start, end, p, x, a) for p, x, a in
                    [([period], [], []), ([], [], []), ([period], [block], []), ([period], [], [booked])]))


# ---------------- REQ-006 Book Appointment ----------------
def _booking(w, start, taken=None, hours=("09:00", "17:00")):
    _p, service = w.shop(hours=hours)
    if taken:
        w.appt(w.user("other@test.com"), service, taken)
    return show(w.book(w.user("c@test.com"), service, start), "status")

@case("EP-006-1", "Free slot in working hours", "Monday 09:00", "201 status=PENDING")
def _(w): return _booking(w, at(0, "09:00"))

@case("EP-006-2", "Overlaps an active booking (BR-002)", "09:00 already taken", "409")
def _(w): return _booking(w, at(0, "09:00"), taken=at(0, "09:00"))

@case("EP-006-3", "Outside working hours", "Monday 20:00", "409")
def _(w): return _booking(w, at(0, "20:00"))

@case("EP-006-4", "Start time in the past", "yesterday", "400")
def _(w): return _booking(w, soon(days=-1).isoformat())

@case("BVA-006-1", "Lead time just below 30 min (BR-003)", "29 min 59 s", "False")
def _(w): return str(lead_time_service.check_lead_time(NOW + timedelta(minutes=29, seconds=59), NOW))

@case("BVA-006-2", "Lead time exactly 30 min", "30 min 00 s", "True")
def _(w): return str(lead_time_service.check_lead_time(NOW + timedelta(minutes=30), NOW))

@case("ST-006-1", "Booking success path", "Monday 10:00", "201 status=PENDING")
def _(w): return _booking(w, at(0, "10:00"))

@case("ST-006-2", "Missing service guard", "service_id = 99999", "404")
def _(w): return show(w.call("POST", "/appointments", w.user("c@test.com"),
                             json={"service_id": 99999, "start_time": at(0, "09:00")}))

@case("BR-006-1", "Lead time branches", "+60 min / +10 min / -10 min", "True, False, False")
def _(w): return joined(*(lead_time_service.check_lead_time(NOW + timedelta(minutes=m), NOW) for m in (60, 10, -10)))

@case("BR-006-2", "DB constraint branch: cancelled row does not block", "09:00 CANCELLED, book again", "201 status=PENDING")
def _(w):
    _p, service = w.shop()
    w.appt(w.user("other@test.com"), service, at(0, "09:00"), status="CANCELLED")
    return show(w.book(w.user("c@test.com"), service, at(0, "09:00")), "status")


# ---------------- REQ-007 View Booking Details ----------------
def _view(w, who):
    provider, service = w.shop()
    owner = w.user("c@test.com")
    appt = w.appt(owner, service, at(0, "09:00"))
    viewer = {"owner": owner, "provider": provider}.get(who) or w.user("v@test.com", who)
    return show(w.call("GET", f"/appointments/{appt.id}", viewer))

@case("EP-007-1", "Owning customer", "own appointment", "200")
def _(w): return _view(w, "owner")

@case("EP-007-2", "Another customer (BR-007)", "not own", "403")
def _(w): return _view(w, "CUSTOMER")

@case("EP-007-3", "Owning provider, then admin", "provider token / admin token", "200, 200")
def _(w):
    first = _view(w, "provider")
    appt = w.db.query(Appointment).one()
    return joined(first, show(w.call("GET", f"/appointments/{appt.id}", w.user("adm@test.com", "ADMIN"))))

@case("BVA-007-1", "Id just outside existing range", "last id + 1", "404")
def _(w):
    _p, service = w.shop()
    owner = w.user("c@test.com")
    appt = w.appt(owner, service, at(0, "09:00"))
    return show(w.call("GET", f"/appointments/{appt.id + 1}", owner))

@case("BVA-007-2", "Lowest existing id", "id = 1", "200")
def _(w): return _view(w, "owner")

@case("ST-007-1", "View success path", "owner request", "200")
def _(w): return _view(w, "owner")

def _u(role, uid):
    return authz.User(uid, role)

_APPT = authz.Appointment(1, customer_id=10, provider_id=20)

@case("BR-007-1", "can_view_appointment branches", "admin / customer / provider / other role", "True, True, True, False")
def _(w): return joined(*(authz.can_view_appointment(_u(r, i), _APPT) for r, i in
                          [("ADMIN", 1), ("CUSTOMER", 10), ("PROVIDER", 20), ("GUEST", 10)]))


# ---------------- REQ-008 Cancel ----------------
def _cancel(w, start, status="PENDING", stranger=False):
    _p, service = w.shop()
    owner = w.user("c@test.com")
    appt = w.appt(owner, service, start, status=status)
    who = w.user("x@test.com") if stranger else owner
    return show(w.call("POST", f"/appointments/{appt.id}/cancel", who), "status")

@case("EP-008-1", "PENDING, 5 h ahead", "owner cancels", "200 status=CANCELLED")
def _(w): return _cancel(w, soon(hours=5))

@case("EP-008-2", "Already COMPLETED", "owner cancels", "409")
def _(w): return _cancel(w, soon(hours=5), status="COMPLETED")

@case("EP-008-3", "Not the owner", "other customer", "403")
def _(w): return _cancel(w, soon(hours=5), stranger=True)

def _window(**delta):
    return str(cancellation_service.check_cancellation_window(NOW + timedelta(**delta), NOW))

@case("BVA-008-1", "Just above the 2 h deadline", "2 h 01 min", "True")
def _(w): return _window(hours=2, minutes=1)

@case("BVA-008-2", "Exactly at the deadline (BR-004)", "2 h 00 min", "False")
def _(w): return _window(hours=2)

@case("BVA-008-3", "Just below the deadline", "1 h 59 min", "False")
def _(w): return _window(hours=1, minutes=59)

@case("ST-008-1", "Cancel persists and frees the slot", "cancel Monday 09:00", "09:00 offered again: True")
def _(w):
    _p, service = w.shop()
    owner = w.user("c@test.com")
    appt = w.appt(owner, service, at(0, "09:00"))
    w.call("POST", f"/appointments/{appt.id}/cancel", owner)
    return f"09:00 offered again: {'09:00' in w.slot_starts(service)}"

@case("BR-008-1", "validate_modifiable branches", "bad status / past / future", "False, False, True")
def _(w): return joined(*(lifecycle_service.validate_modifiable(s, NOW + timedelta(hours=h), NOW)
                          for s, h in [("COMPLETED", 5), ("PENDING", -1), ("PENDING", 5)]))


# ---------------- REQ-009 Reschedule ----------------
def _reschedule(w, new_start, old_start=None, status="PENDING", taken=None):
    _p, service = w.shop()
    owner = w.user("c@test.com")
    if taken:
        w.appt(w.user("other@test.com"), service, taken)
    appt = w.appt(owner, service, old_start or at(0, "09:00"), status=status)
    response = w.call("POST", f"/appointments/{appt.id}/reschedule", owner, json={"start_time": new_start})
    return response, appt

@case("EP-009-1", "New slot free", "09:00 to 11:00", "200, same id: True, rows: 1")
def _(w):
    response, appt = _reschedule(w, at(0, "11:00"))
    return f"{response.status_code}, same id: {response.json()['id'] == appt.id}, rows: {w.db.query(Appointment).count()}"

@case("EP-009-2", "New slot taken", "move to booked 11:00", "409")
def _(w): return show(_reschedule(w, at(0, "11:00"), taken=at(0, "11:00"))[0])

@case("EP-009-3", "Appointment CANCELLED", "move cancelled row", "409")
def _(w): return show(_reschedule(w, at(0, "11:00"), status="CANCELLED")[0])

def _lead(**delta):
    return str(lead_time_service.check_lead_time(NOW + timedelta(**delta), NOW))

@case("BVA-009-1", "New start just below 30 min lead (BR-003)", "29 min 59 s", "False")
def _(w): return _lead(minutes=29, seconds=59)

@case("BVA-009-2", "New start exactly at 30 min lead", "30 min 00 s", "True")
def _(w): return _lead(minutes=30)

@case("BVA-009-3", "Old start exactly at 2 h deadline (BR-004)", "2 h 00 min", "False")
def _(w): return _window(hours=2)

@case("BVA-009-4", "Old start just above the deadline", "2 h 01 min", "True")
def _(w): return _window(hours=2, minutes=1)

@case("ST-009-1", "Row updated in place", "09:00 to 10:00", "200 start=10:00")
def _(w):
    response, _a = _reschedule(w, at(0, "10:00"))
    w.db.expire_all()
    stored = w.db.query(Appointment).one().start_time.astimezone(slots.AMMAN_TZ)
    return f"{response.status_code} start={stored:%H:%M}"

@case("ST-009-2", "Deadline guard: old start inside 2 h", "old = now + 1 h", "409")
def _(w): return show(_reschedule(w, at(0, "11:00"), old_start=soon(hours=1))[0])

@case("BR-009-1", "Guard branches together", "past lead / taken / ok", "400, 409, 200")
def _(w):
    response, appt = _reschedule(w, soon(minutes=5).isoformat(), taken=at(0, "11:00"))
    owner = w.db.get(User, appt.customer_id)
    others = [w.call("POST", f"/appointments/{appt.id}/reschedule", owner, json={"start_time": s})
              for s in (at(0, "11:00"), at(0, "12:00"))]
    return joined(show(response), *map(show, others))


# ---------------- REQ-010 History ----------------
def _history(w, *offsets):
    _p, service = w.shop()
    owner = w.user("c@test.com")
    for hhmm in offsets:
        w.appt(owner, service, at(0, hhmm))
    rows = w.call("GET", "/appointments/history/mine", owner).json()
    return f"{len(rows)} rows" + (": " + joined(*(r["start_time"][11:16] for r in _amman(rows))) if rows else "")

def _amman(rows):
    return [{"start_time": datetime.fromisoformat(r["start_time"]).astimezone(slots.AMMAN_TZ).isoformat()} for r in rows]

@case("EP-010-1", "Two bookings", "09:00 and 11:00", "2 rows: 11:00, 09:00")
def _(w): return _history(w, "09:00", "11:00")

@case("EP-010-2", "Customer without bookings", "none", "0 rows")
def _(w): return _history(w)

@case("BVA-010-1", "0 appointments", "count = 0", "0 rows")
def _(w): return _history(w)

@case("BVA-010-2", "1 appointment", "count = 1", "1 rows: 09:00")
def _(w): return _history(w, "09:00")

def _record(i, customer, provider, hours, status="PENDING"):
    return listing.AppointmentRecord(i, customer, provider, NOW + timedelta(hours=hours), status)

@case("ST-010-1", "booking_history sorts newest first", "ids 1 (+1 h), 2 (+2 h)", "[2, 1]")
def _(w): return str([a.id for a in listing.booking_history([_record(1, 5, 9, 1), _record(2, 5, 9, 2)], 5)])

@case("BR-010-1", "Customer isolation", "own row / other row", "[1]")
def _(w): return str([a.id for a in listing.booking_history([_record(1, 5, 9, 1), _record(2, 6, 9, 2)], 5)])


# ---------------- REQ-011 Provider Registration ----------------
@case("EP-011-1", "Provider with bio", "role=PROVIDER, bio=Haircut pro", "201 role=PROVIDER bio=Haircut pro")
def _(w): return show(w.register("p@test.com", role="PROVIDER", bio="Haircut pro"), "role", "bio")

@case("EP-011-2", "Duplicate provider email", "existing email", "409")
def _(w):
    w.user("p@test.com", "PROVIDER")
    return show(w.register("p@test.com", role="PROVIDER"))

@case("BVA-011-1", "Password length 7", "Prov123", "422")
def _(w): return show(w.register("p@test.com", "Prov123", "PROVIDER"))

@case("BVA-011-2", "Password length 8", "Prov1234", "201")
def _(w): return show(w.register("p@test.com", "Prov1234", "PROVIDER"))

@case("ST-011-1", "Bio stored", "register with bio", "stored bio=Barber")
def _(w):
    w.register("p@test.com", role="PROVIDER", bio="Barber")
    return f"stored bio={w.db.query(User).one().bio}"

@case("BR-011-1", "Role validation branches", "PROVIDER / ADMIN", "201, 422")
def _(w): return joined(show(w.register("p@test.com", role="PROVIDER")), show(w.register("a@test.com", role="ADMIN")))


# ---------------- REQ-012 Manage Service ----------------
def _new_service(w, name, duration):
    provider = w.user("p@test.com", "PROVIDER")
    return show(w.call("POST", "/services", provider, json={"name": name, "duration_minutes": duration}), "is_active")

def _remove(w, status=None, who="PROVIDER"):
    provider, service = w.shop()
    if status:
        w.appt(w.user("c@test.com"), service, at(0, "09:00"), status=status)
    actor = provider if who == "PROVIDER" else w.user("act@test.com", who)
    return show(w.call("DELETE", f"/services/{service.id}", actor), "is_active")

@case("EP-012-1", "Valid service", "Consultation, 30", "201 is_active=True")
def _(w): return _new_service(w, "Consultation", 30)

@case("EP-012-2", "Blank name", "'   ', 30", "400")
def _(w): return _new_service(w, "   ", 30)

@case("EP-012-3", "Deactivate with active booking (BR-009)", "PENDING appointment", "409")
def _(w): return _remove(w, "PENDING")

@case("EP-012-4", "Deactivate with only cancelled", "CANCELLED appointment", "200 is_active=False")
def _(w): return _remove(w, "CANCELLED")

@case("BVA-012-1", "Duration on the invalid boundary", "0", "400")
def _(w): return _new_service(w, "S", 0)

@case("BVA-012-2", "Duration on the valid boundary", "1", "201 is_active=True")
def _(w): return _new_service(w, "S", 1)

@case("BVA-012-3", "Negative duration", "-5", "400")
def _(w): return _new_service(w, "S", -5)

@case("ST-012-1", "Create then deactivate", "own service", "201, 200")
def _(w):
    provider = w.user("p@test.com", "PROVIDER")
    made = w.call("POST", "/services", provider, json={"name": "S", "duration_minutes": 15})
    return joined(show(made), show(w.call("DELETE", f"/services/{made.json()['id']}", provider)))

@case("BR-012-1", "can_deactivate_service branches", "PENDING / CANCELLED / none", "False, True, True")
def _(w):
    rows = lambda s: [slots.AppointmentRange(NOW, NOW, s)]
    return joined(*map(catalog_service.can_deactivate_service, [rows("PENDING"), rows("CANCELLED"), []]))


# ---------------- REQ-013 Working Hours ----------------
def _periods(w, *periods):
    provider = w.user("p@test.com", "PROVIDER")
    return joined(*(show(w.add_hours(provider, a, b)) for a, b in periods))

@case("EP-013-1", "Valid period", "09:00-12:00", "201")
def _(w): return _periods(w, ("09:00", "12:00"))

@case("EP-013-2", "Second non-overlapping period", "09-12 then 13-17", "201, 201")
def _(w): return _periods(w, ("09:00", "12:00"), ("13:00", "17:00"))

@case("EP-013-3", "Overlapping period (BR-011)", "09-12 then 11-14", "201, 409")
def _(w): return _periods(w, ("09:00", "12:00"), ("11:00", "14:00"))

@case("BVA-013-1", "start = end (BR-012)", "09:00-09:00", "400")
def _(w): return _periods(w, ("09:00", "09:00"))

@case("BVA-013-2", "start one minute before end", "09:00-09:01", "201")
def _(w): return _periods(w, ("09:00", "09:01"))

@case("ST-013-1", "Period stored", "09:00-12:00", "rows: 1")
def _(w):
    from app.models.models import WorkingPeriod
    _periods(w, ("09:00", "12:00"))
    return f"rows: {w.db.query(WorkingPeriod).count()}"

@case("BR-013-1", "Validity and overlap branches", "valid / reversed / overlap / disjoint", "True, False, True, False")
def _(w):
    existing = [slots.WorkingPeriod(0, time(9), time(12))]
    return joined(slots.is_valid_period(time(9), time(10)), slots.is_valid_period(time(10), time(9)),
                  slots.period_overlaps_existing(time(11), time(13), existing),
                  slots.period_overlaps_existing(time(12), time(13), existing))


# ---------------- REQ-014 Availability Exceptions ----------------
def _exception(w, start, end, kind="BLOCKED", booked=None):
    provider, service = w.shop()
    if booked:
        w.appt(w.user("c@test.com"), service, at(0, booked), minutes=60)
    return show(w.block(provider, start, end, kind))

@case("EP-014-1", "BLOCKED, no booking", "09:00-10:00", "201")
def _(w): return _exception(w, "09:00", "10:00")

@case("EP-014-2", "BLOCKED over a booking (BR-013)", "block 10:00-11:00", "409")
def _(w): return _exception(w, "10:00", "11:00", booked="10:00")

@case("EP-014-3", "ADDED skips conflict check", "ADDED 10:00-11:00", "201")
def _(w): return _exception(w, "10:00", "11:00", kind="ADDED", booked="10:00")

@case("BVA-014-1", "Block ends where booking starts", "09:00-10:00 vs 10:00", "201")
def _(w): return _exception(w, "09:00", "10:00", booked="10:00")

@case("BVA-014-2", "Block overlaps by one minute", "09:00-10:01 vs 10:00", "409")
def _(w): return _exception(w, "09:00", "10:01", booked="10:00")

@case("ST-014-1", "Web form shows conflict banner", "POST /provider/exceptions", "banner with BR-013: True")
def _(w):
    provider, service = w.shop()
    w.appt(w.user("c@test.com"), service, at(0, "10:00"))
    web = TestClient(app)
    web.post("/login", data={"email": provider.email, "password": PW})
    page = web.post("/provider/exceptions",
                    data={"date": day(0), "start_time": "10:00", "end_time": "11:00", "kind": "BLOCKED"})
    return f"banner with BR-013: {'BR-013' in page.text}"

@case("BR-014-1", "Conflict function branches", "active / cancelled / disjoint", "True, False, False")
def _(w):
    a, b = NOW, NOW + timedelta(hours=1)
    check = slots.exception_conflicts_with_appointments
    return joined(check(a, b, [slots.AppointmentRange(a, b, "PENDING")]),
                  check(a, b, [slots.AppointmentRange(a, b, "CANCELLED")]),
                  check(a, b, [slots.AppointmentRange(b, b + timedelta(hours=1), "PENDING")]))


# ---------------- REQ-015 Upcoming ----------------
def _upcoming(*rows):
    return str([a.id for a in listing.upcoming_appointments(list(rows), 9, NOW)])

@case("EP-015-1", "Future active rows", "id1 +2 h, id2 +1 h", "[2, 1]")
def _(w): return _upcoming(_record(1, 5, 9, 2), _record(2, 5, 9, 1))

@case("EP-015-2", "Past and cancelled rows", "id1 past, id2 CANCELLED", "[]")
def _(w): return _upcoming(_record(1, 5, 9, -1), _record(2, 5, 9, 1, "CANCELLED"))

@case("BVA-015-1", "start = now", "now", "[]")
def _(w): return _upcoming(_record(1, 5, 9, 0))

@case("BVA-015-2", "start = now + 1 s", "now + 1 s", "[1]")
def _(w): return _upcoming(listing.AppointmentRecord(1, 5, 9, NOW + timedelta(seconds=1), "PENDING"))

@case("ST-015-1", "Provider endpoint", "one future booking", "200 rows=1")
def _(w):
    provider, service = w.shop()
    w.appt(w.user("c@test.com"), service, at(0, "09:00"))
    response = w.call("GET", "/appointments/upcoming/mine", provider)
    return f"{response.status_code} rows={len(response.json())}"

@case("BR-015-1", "Ownership filter", "own / another provider", "[1]")
def _(w): return _upcoming(_record(1, 5, 9, 1), _record(2, 5, 8, 1))


# ---------------- REQ-016 Update Status ----------------
def _transition(w, current, *new, stranger=False):
    provider, service = w.shop()
    appt = w.appt(w.user("c@test.com"), service, at(0, "09:00"), status=current)
    who = w.user("x@test.com", "PROVIDER") if stranger else provider
    return joined(*(show(w.set_status(who, appt, s), "status") for s in new))

@case("EP-016-1", "Provider confirms", "PENDING to CONFIRMED", "200 status=CONFIRMED")
def _(w): return _transition(w, "PENDING", "CONFIRMED")

@case("EP-016-2", "Complete", "CONFIRMED to COMPLETED", "200 status=COMPLETED")
def _(w): return _transition(w, "CONFIRMED", "COMPLETED")

@case("EP-016-3", "No show", "CONFIRMED to NO_SHOW", "200 status=NO_SHOW")
def _(w): return _transition(w, "CONFIRMED", "NO_SHOW")

@case("EP-016-4", "Invalid jump (BR-008)", "PENDING to COMPLETED", "409")
def _(w): return _transition(w, "PENDING", "COMPLETED")

@case("BVA-016-1", "Leave terminal COMPLETED", "to PENDING", "409")
def _(w): return _transition(w, "COMPLETED", "PENDING")

@case("BVA-016-2", "Leave terminal NO_SHOW", "to COMPLETED", "409")
def _(w): return _transition(w, "NO_SHOW", "COMPLETED")

@case("ST-016-1", "Two valid steps", "CONFIRMED then COMPLETED", "200 status=CONFIRMED, 200 status=COMPLETED")
def _(w): return _transition(w, "PENDING", "CONFIRMED", "COMPLETED")

@case("BR-016-1", "Ownership branch", "another provider", "403")
def _(w): return _transition(w, "PENDING", "CONFIRMED", stranger=True)


# ---------------- REQ-017 / REQ-018 Accounts ----------------
def _toggle(w, actor_role, action, target_role="CUSTOMER", active=True):
    target = w.user("t@test.com", target_role, active=active)
    actor = w.user("actor@test.com", actor_role)
    return show(w.call("POST", f"/admin/users/{target.id}/{action}", actor), "is_active")

@case("EP-017-1", "Admin deactivates customer", "active target", "200 is_active=False")
def _(w): return _toggle(w, "ADMIN", "deactivate")

@case("EP-017-2", "Admin reactivates", "inactive target", "200 is_active=True")
def _(w): return _toggle(w, "ADMIN", "activate", active=False)

@case("EP-017-3", "Non-admin attempts", "customer token", "403")
def _(w): return _toggle(w, "CUSTOMER", "deactivate")

@case("BVA-017-1", "Id just outside existing range", "last id + 1", "404")
def _(w):
    admin = w.user("a@test.com", "ADMIN")
    return show(w.call("POST", f"/admin/users/{admin.id + 1}/deactivate", admin))

@case("BVA-017-2", "Lowest existing id", "id = 1", "200 is_active=False")
def _(w): return _toggle(w, "ADMIN", "deactivate")

@case("ST-017-1", "Flag toggled, history kept", "deactivate user with 1 booking", "200, bookings kept: 1")
def _(w):
    _p, service = w.shop()
    customer = w.user("c@test.com")
    w.appt(customer, service, at(0, "09:00"))
    response = w.call("POST", f"/admin/users/{customer.id}/deactivate", w.user("a@test.com", "ADMIN"))
    return f"{response.status_code}, bookings kept: {w.db.query(Appointment).count()}"

@case("BR-017-1", "can_manage_accounts branches", "ADMIN / CUSTOMER / PROVIDER", "True, False, False")
def _(w): return joined(*map(admin_service.can_manage_accounts, ["ADMIN", "CUSTOMER", "PROVIDER"]))

@case("EP-018-1", "Admin suspends provider", "active provider", "200 is_active=False")
def _(w): return _toggle(w, "ADMIN", "deactivate", "PROVIDER")

@case("EP-018-2", "Admin reactivates provider", "inactive provider", "200 is_active=True")
def _(w): return _toggle(w, "ADMIN", "activate", "PROVIDER", active=False)

@case("EP-018-3", "Provider suspends another", "provider token", "403")
def _(w): return _toggle(w, "PROVIDER", "deactivate", "PROVIDER")

@case("BVA-018-1", "Suspended provider logs in", "is_active=False", "401")
def _(w):
    w.user("p@test.com", "PROVIDER", active=False)
    return show(w.login("p@test.com"))

@case("BVA-018-2", "Active provider logs in", "is_active=True", "200")
def _(w):
    w.user("p@test.com", "PROVIDER")
    return show(w.login("p@test.com"))

@case("ST-018-1", "Suspend then reactivate", "login after each step", "401, 200")
def _(w):
    provider = w.user("p@test.com", "PROVIDER")
    admin = w.user("a@test.com", "ADMIN")
    results = []
    for action in ("deactivate", "activate"):
        w.call("POST", f"/admin/users/{provider.id}/{action}", admin)
        results.append(show(w.login("p@test.com")))
    return joined(*results)

@case("BR-018-1", "Profile visibility after suspension", "active then suspended", "200, 404")
def _(w):
    provider = w.user("p@test.com", "PROVIDER")
    before = show(w.call("GET", f"/providers/{provider.id}"))
    w.call("POST", f"/admin/users/{provider.id}/deactivate", w.user("a@test.com", "ADMIN"))
    return joined(before, show(w.call("GET", f"/providers/{provider.id}")))


# ---------------- REQ-019 Catalog Oversight ----------------
@case("EP-019-1", "Admin, unused service", "no appointments", "200 is_active=False")
def _(w): return _remove(w, who="ADMIN")

@case("EP-019-2", "Admin, service in use (BR-009)", "CONFIRMED appointment", "409")
def _(w): return _remove(w, "CONFIRMED", who="ADMIN")

@case("EP-019-3", "Customer attempts", "customer token", "403")
def _(w): return _remove(w, who="CUSTOMER")

@case("BVA-019-1", "0 active appointments", "count = 0", "200 is_active=False")
def _(w): return _remove(w, who="ADMIN")

@case("BVA-019-2", "1 active appointment", "count = 1", "409")
def _(w): return _remove(w, "PENDING", who="ADMIN")

@case("ST-019-1", "Removed from catalog", "admin deactivates", "catalog items=0")
def _(w):
    _p, service = w.shop()
    w.call("DELETE", f"/services/{service.id}", w.user("a@test.com", "ADMIN"))
    return f"catalog items={len(w.call('GET', '/services').json())}"

@case("BR-019-1", "Oversight and ownership branches", "other provider / admin", "403, 200 is_active=False")
def _(w):
    _p, service = w.shop()
    url = f"/services/{service.id}"
    return joined(show(w.call("DELETE", url, w.user("x@test.com", "PROVIDER"))),
                  show(w.call("DELETE", url, w.user("a@test.com", "ADMIN")), "is_active"))


# ---------------- REQ-020 Monitor ----------------
def _monitor(w, query="", who="ADMIN"):
    _p, service = w.shop()
    first = w.user("c1@test.com")
    w.appt(first, service, at(0, "09:00"))
    w.appt(w.user("c2@test.com"), service, at(0, "10:00"), status="CONFIRMED")
    response = w.call("GET", "/appointments/all/monitor" + query.format(c=first.id, p=service.provider_id),
                      w.user("m@test.com", who))
    return f"{response.status_code} rows={len(response.json())}" if response.status_code == 200 else show(response)

@case("EP-020-1", "Admin lists all", "no filter", "200 rows=2")
def _(w): return _monitor(w)

@case("EP-020-2", "Admin filters by customer", "customer_id", "200 rows=1")
def _(w): return _monitor(w, "?customer_id={c}")

@case("EP-020-3", "Non-admin", "customer token", "403")
def _(w): return _monitor(w, who="CUSTOMER")

@case("BVA-020-1", "Filter matches 0 rows", "status=NO_SHOW", "200 rows=0")
def _(w): return _monitor(w, "?status=NO_SHOW")

@case("BVA-020-2", "Filter matches 1 row", "status=CONFIRMED", "200 rows=1")
def _(w): return _monitor(w, "?status=CONFIRMED")

@case("ST-020-1", "All filters together", "provider, customer, status", "200 rows=1")
def _(w): return _monitor(w, "?provider_id={p}&customer_id={c}&status=PENDING")

@case("BR-020-1", "Admin is view-only", "can_view / can_modify for ADMIN", "True, False")
def _(w): return joined(authz.can_view_appointment(_u("ADMIN", 1), _APPT),
                        authz.can_modify_appointment(_u("ADMIN", 1), _APPT))
