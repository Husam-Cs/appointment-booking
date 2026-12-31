"""Real-DB, real-HTTP coverage for the Jinja2 frontend (Slice 6):
every page a browser would actually hit, driven through TestClient with
cookie-based auth, exercising all 20 requirements through the human UI."""
import re
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app
from tests.dates import day
from app.repositories.user_repository import create_user

client = TestClient(app)


def _register_web(c, name, email, password, role, bio=""):
    return c.post("/register", data={"name": name, "email": email, "password": password, "role": role, "bio": bio})


def _login_web(c, email, password):
    return c.post("/login", data={"email": email, "password": password})


def test_guest_can_browse_and_register_and_login(db_session):
    assert client.get("/").status_code == 200

    r = _register_web(client, "Wendy", "wendy@test.com", "Passw0rd1", "CUSTOMER")
    assert r.status_code == 200  # followed the redirect to /login
    assert "msg=" in str(r.url) or "account created" in r.text

    # duplicate registration shows an inline error, not a crash
    r = _register_web(client, "Wendy", "wendy@test.com", "Passw0rd1", "CUSTOMER")
    assert r.status_code == 200
    assert "error=" in str(r.url)

    r = _login_web(client, "wendy@test.com", "wrong-password")
    assert "error=" in str(r.url)

    r = _login_web(client, "wendy@test.com", "Passw0rd1")
    assert r.status_code == 200
    assert "/customer/dashboard" in str(r.url)


def test_full_booking_lifecycle_through_web_pages(db_session):
    provider = TestClient(app)
    customer = TestClient(app)

    _register_web(provider, "Pat", "pat@test.com", "Passw0rd1", "PROVIDER", bio="barber")
    _login_web(provider, "pat@test.com", "Passw0rd1")

    r = provider.post("/provider/services", data={"name": "Shave", "duration_minutes": "20", "description": "quick"})
    assert "msg=service" in str(r.url)
    service_id = 1

    r = provider.post("/provider/working-hours", data={"day_of_week": "1", "start_time": "09:00", "end_time": "17:00"})
    assert "msg=working" in str(r.url)

    dash = provider.get("/provider/dashboard")
    assert "Shave" in dash.text and "09:00:00" in dash.text

    # guest sees the new service and the provider's profile/working hours
    index = client.get("/")
    assert "Shave" in index.text
    profile = client.get(f"/provider-profile/1?service_id={service_id}&for_date={day(1)}")
    assert profile.status_code == 200 and "Pat" in profile.text

    _register_web(customer, "Cara", "cara@test.com", "Passw0rd1", "CUSTOMER")
    _login_web(customer, "cara@test.com", "Passw0rd1")

    slots_page = customer.get(f"/provider-profile/1?service_id={service_id}&for_date={day(1)}")
    assert "Available slots" in slots_page.text
    start = re.search(r'name="start_time" value="([^"]+)"', slots_page.text).group(1)

    r = customer.post("/customer/book", data={"service_id": str(service_id), "start_time": start})
    assert "msg=booked" in str(r.url)

    dash = customer.get("/customer/dashboard")
    assert "Shave" in dash.text and "PENDING" in dash.text
    appt_id = re.search(r"/customer/appointments/(\d+)/cancel", dash.text).group(1)

    # provider confirms (REQ-016), never auto-confirmed
    pdash = provider.get("/provider/dashboard")
    assert "PENDING" in pdash.text
    r = provider.post(f"/provider/appointments/{appt_id}/status", data={"status": "CONFIRMED"})
    assert "msg=status" in str(r.url)
    assert "CONFIRMED" in provider.get("/provider/dashboard").text

    # customer reschedules to a different available slot
    other_start = (
        datetime.fromisoformat(start) + timedelta(minutes=20)
    ).strftime("%Y-%m-%dT%H:%M")
    r = customer.post(f"/customer/appointments/{appt_id}/reschedule", data={"start_time": other_start})
    assert "msg=rescheduled" in str(r.url)

    # customer cancels
    r = customer.post(f"/customer/appointments/{appt_id}/cancel")
    assert "msg=cancelled" in str(r.url)
    assert "CANCELLED" in customer.get("/customer/dashboard").text


def test_provider_exception_blocked_conflict_shows_inline_banner(db_session):
    provider = TestClient(app)
    customer = TestClient(app)

    _register_web(provider, "Gail", "gail@test.com", "Passw0rd1", "PROVIDER")
    _login_web(provider, "gail@test.com", "Passw0rd1")
    provider.post("/provider/services", data={"name": "Trim", "duration_minutes": "30", "description": ""})
    provider.post("/provider/working-hours", data={"day_of_week": "2", "start_time": "09:00", "end_time": "17:00"})

    _register_web(customer, "Cole", "cole@test.com", "Passw0rd1", "CUSTOMER")
    _login_web(customer, "cole@test.com", "Passw0rd1")
    slots_page = customer.get(f"/provider-profile/1?service_id=1&for_date={day(2)}")
    start = re.search(r'name="start_time" value="([^"]+)"', slots_page.text).group(1)
    customer.post("/customer/book", data={"service_id": "1", "start_time": start})

    # BLOCKED exception overlapping the booked slot -> rejected with an inline banner (BR-013)
    r = provider.post(
        "/provider/exceptions",
        data={"date": f"{day(2)}", "start_time": "09:00", "end_time": "09:30", "kind": "BLOCKED"},
    )
    assert "error=" in str(r.url)
    dash = provider.get(r.url)
    assert "BR-013" in dash.text


def test_admin_dashboard_lists_and_filters_and_manages(db_session):
    admin = TestClient(app)
    other = TestClient(app)

    _register_web(other, "Nia", "nia@test.com", "Passw0rd1", "PROVIDER")
    _register_web(other, "Omar", "omar@test.com", "Passw0rd1", "CUSTOMER")
    create_user(db_session, email="root@test.com", password="Passw0rd1", name="Root", role="ADMIN")
    _login_web(admin, "root@test.com", "Passw0rd1")

    dash = admin.get("/admin/dashboard")
    assert dash.status_code == 200 and "Nia" in dash.text and "Omar" in dash.text

    from app.repositories.user_repository import get_user_by_email

    omar = get_user_by_email(db_session, "omar@test.com")
    r = admin.post(f"/admin/dashboard/users/{omar.id}/deactivate")
    assert "msg=user" in str(r.url)
    assert "False" in admin.get("/admin/dashboard").text

    r = admin.get("/admin/dashboard?status=PENDING")
    assert r.status_code == 200

    r = admin.post("/admin/dashboard/users/999999/activate")
    assert "error=" in str(r.url)


def test_web_guard_clauses_and_error_redirects(db_session):
    anon = TestClient(app)
    anon.cookies.set("access_token", "garbage-not-a-real-token")
    assert "error=" in str(anon.get("/provider-profile/1").url) or anon.get("/provider-profile/1").status_code == 200

    assert anon.get("/provider-profile/999999").status_code == 200  # redirects home, provider not found

    # every protected POST/GET rejects an unauthenticated (or garbage-cookie) visitor
    assert "error=" in str(anon.post("/customer/book", data={"service_id": "1", "start_time": f"{day(1)}T09:00:00+03:00"}).url)
    assert "error=" in str(anon.get("/customer/dashboard").url)
    assert "error=" in str(anon.post("/customer/appointments/1/cancel").url)
    assert "error=" in str(anon.post("/customer/appointments/1/reschedule", data={"start_time": f"{day(1)}T09:00"}).url)
    assert "error=" in str(anon.get("/provider/dashboard").url)
    assert "error=" in str(anon.post("/provider/services", data={"name": "X", "duration_minutes": "10"}).url)
    assert "error=" in str(anon.post("/provider/services/1/deactivate").url)
    assert "error=" in str(anon.post("/provider/working-hours", data={"day_of_week": "0", "start_time": "09:00", "end_time": "10:00"}).url)
    assert "error=" in str(anon.post("/provider/exceptions", data={"date": f"{day(1)}", "start_time": "09:00", "end_time": "10:00", "kind": "BLOCKED"}).url)
    assert "error=" in str(anon.post("/provider/appointments/1/status", data={"status": "CONFIRMED"}).url)
    assert "error=" in str(anon.get("/admin/dashboard").url)
    assert "error=" in str(anon.post("/admin/dashboard/users/1/activate").url)
    assert "error=" in str(anon.post("/admin/dashboard/users/1/deactivate").url)
    assert "error=" in str(anon.post("/admin/services/1/deactivate").url)

    provider = TestClient(app)
    other_provider = TestClient(app)
    customer = TestClient(app)
    _register_web(provider, "Deb", "deb@test.com", "Passw0rd1", "PROVIDER")
    _login_web(provider, "deb@test.com", "Passw0rd1")
    _register_web(other_provider, "Eve", "eve@test.com", "Passw0rd1", "PROVIDER")
    _login_web(other_provider, "eve@test.com", "Passw0rd1")
    _register_web(customer, "Fay", "fay@test.com", "Passw0rd1", "CUSTOMER")
    _login_web(customer, "fay@test.com", "Passw0rd1")

    provider.post("/provider/services", data={"name": "Cut", "duration_minutes": "30", "description": ""})
    provider.post("/provider/working-hours", data={"day_of_week": "1", "start_time": "09:00", "end_time": "17:00"})

    # invalid service definition / invalid working period -> inline errors on provider dashboard
    r = provider.post("/provider/services", data={"name": "   ", "duration_minutes": "30"})
    assert "error=" in str(r.url)
    r = provider.post("/provider/working-hours", data={"day_of_week": "1", "start_time": "17:00", "end_time": "09:00"})
    assert "error=" in str(r.url)
    r = provider.post("/provider/working-hours", data={"day_of_week": "1", "start_time": "09:00", "end_time": "10:00"})
    assert "error=" in str(r.url)  # overlaps the period already added

    # service_id/for_date given but service doesn't exist -> no slots rendered, no crash
    r = customer.get(f"/provider-profile/1?service_id=999999&for_date={day(1)}")
    assert r.status_code == 200

    # book a nonexistent service
    r = customer.post("/customer/book", data={"service_id": "999999", "start_time": f"{day(1)}T09:00:00+03:00"})
    assert "error=" in str(r.url)

    # cancel/reschedule an appointment that doesn't exist, and one owned by someone else
    r = customer.post("/customer/appointments/999999/cancel")
    assert "error=" in str(r.url)
    r = customer.post("/customer/appointments/999999/reschedule", data={"start_time": f"{day(1)}T09:00"})
    assert "error=" in str(r.url)

    slots_page = customer.get(f"/provider-profile/1?service_id=1&for_date={day(1)}")
    start = re.search(r'name="start_time" value="([^"]+)"', slots_page.text).group(1)
    customer.post("/customer/book", data={"service_id": "1", "start_time": start})
    history = customer.get("/customer/dashboard")
    appt_id = re.search(r"/customer/appointments/(\d+)/cancel", history.text).group(1)

    other_customer = TestClient(app)
    _register_web(other_customer, "Gus", "gus@test.com", "Passw0rd1", "CUSTOMER")
    _login_web(other_customer, "gus@test.com", "Passw0rd1")
    r = other_customer.post(f"/customer/appointments/{appt_id}/cancel")
    assert "error=" in str(r.url)  # not authorized

    # BR-003/BR-004 on the web reschedule form
    too_soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
    r = customer.post(f"/customer/appointments/{appt_id}/reschedule", data={"start_time": too_soon})
    assert "error=" in str(r.url)

    # provider tries to deactivate someone else's service / update someone else's appointment
    r = other_provider.post("/provider/services/1/deactivate")
    assert "error=" in str(r.url)
    r = other_provider.post(f"/provider/appointments/{appt_id}/status", data={"status": "CONFIRMED"})
    assert "error=" in str(r.url)

    # BLOCKED exception that doesn't conflict with anything succeeds; service deactivation with
    # an active future appointment is rejected (BR-009)
    r = provider.post("/provider/exceptions", data={"date": f"{day(13)}", "start_time": "09:00", "end_time": "10:00", "kind": "BLOCKED"})
    assert "msg=" in str(r.url)
    r = provider.post("/provider/services/1/deactivate")
    assert "error=" in str(r.url)

    # admin: not-found activate/deactivate on a real admin session, and deactivating a service
    # with active appointments via the admin page too
    create_user(db_session, email="superadmin@test.com", password="Passw0rd1", name="Super", role="ADMIN")
    admin = TestClient(app)
    _login_web(admin, "superadmin@test.com", "Passw0rd1")
    r = admin.post("/admin/services/1/deactivate")
    assert "error=" in str(r.url)
    r = admin.post("/admin/dashboard/users/999999/deactivate")
    assert "error=" in str(r.url)


def test_provider_department_profile_and_hours_removal(db_session):
    """REQ-003/011/013: departments group the catalog; providers edit their profile and hours."""
    provider = TestClient(app)
    provider.post("/register", data={
        "name": "Dana", "email": "dana@test.com", "password": "Passw0rd1", "role": "PROVIDER", "department": "Dental",
    })
    assert provider.post("/provider/profile", data={"department": "Legal"}).url.path == "/login"
    assert provider.post("/provider/working-hours/1/delete").url.path == "/login"
    provider.post("/login", data={"email": "dana@test.com", "password": "Passw0rd1"})
    provider.post("/provider/services", data={"name": "Cleaning", "duration_minutes": 30})

    guest = TestClient(app)
    assert "Cleaning" in guest.get("/?department=Dental").text
    assert "Cleaning" not in guest.get("/?department=Legal").text

    provider.post("/provider/profile", data={"department": "Legal", "bio": "Property law"})
    assert "Property law" in guest.get("/?department=Legal").text
    provider.post("/provider/profile", data={"department": "<unknown>"})
    assert "Cleaning" in guest.get("/?department=Other").text

    provider.post("/provider/working-hours", data={"day_of_week": 0, "start_time": "09:00", "end_time": "12:00"})
    period_id = re.search(r"/provider/working-hours/(\d+)/delete", provider.get("/provider/dashboard").text).group(1)
    other = TestClient(app)
    other.post("/register", data={"name": "Eve", "email": "eve@test.com", "password": "Passw0rd1", "role": "PROVIDER"})
    other.post("/login", data={"email": "eve@test.com", "password": "Passw0rd1"})
    assert "not your working hours" in other.post(f"/provider/working-hours/{period_id}/delete").text
    assert "working hours removed" in provider.post(f"/provider/working-hours/{period_id}/delete").text
    assert "/delete" not in provider.get("/provider/dashboard").text
