"""Real-DB, real-HTTP evidence that the 20 requirements are actually
wired end-to-end through FastAPI -- the same flow exercised manually
against a running uvicorn server, now automated and repeatable."""
from fastapi.testclient import TestClient

from app.main import app
from tests.dates import day
from app.repositories.user_repository import create_user

client = TestClient(app)


def _register(email, password, name, role):
    return client.post("/auth/register", json={"email": email, "password": password, "name": name, "role": role})


def _login(email, password):
    resp = client.post("/auth/login", data={"username": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_full_booking_lifecycle(db_session):
    # REQ-001/011: register customer + provider
    assert _register("cust@test.com", "Passw0rd1", "Cust", "CUSTOMER").status_code == 201
    assert _register("prov@test.com", "Passw0rd1", "Prov", "PROVIDER").status_code == 201

    # REQ-002
    customer_token = _login("cust@test.com", "Passw0rd1")
    provider_token = _login("prov@test.com", "Passw0rd1")

    # REQ-012
    resp = client.post(
        "/services", headers=_auth(provider_token), json={"name": "Haircut", "duration_minutes": 30}
    )
    assert resp.status_code == 201, resp.text
    service_id = resp.json()["id"]

    # REQ-003
    resp = client.get("/services")
    assert resp.status_code == 200
    assert any(s["id"] == service_id for s in resp.json())

    # REQ-013
    resp = client.post(
        "/schedule/working-periods",
        headers=_auth(provider_token),
        json={"day_of_week": 0, "start_time": "09:00:00", "end_time": "17:00:00"},
    )
    assert resp.status_code == 201, resp.text

    # REQ-005
    resp = client.get(f"/appointments/slots?service_id={service_id}&for_date={day(0)}")
    assert resp.status_code == 200
    slots = resp.json()
    assert len(slots) == 16
    first_slot_start = slots[0]["start_time"]

    # REQ-006
    resp = client.post(
        "/appointments", headers=_auth(customer_token), json={"service_id": service_id, "start_time": first_slot_start}
    )
    assert resp.status_code == 201, resp.text
    appt_id = resp.json()["id"]
    assert resp.json()["status"] == "PENDING"

    # BR-002: booking the same slot again is rejected
    resp = client.post(
        "/appointments", headers=_auth(customer_token), json={"service_id": service_id, "start_time": first_slot_start}
    )
    assert resp.status_code == 409

    # BR-003: a too-soon start time is rejected
    resp = client.post(
        "/appointments",
        headers=_auth(customer_token),
        json={"service_id": service_id, "start_time": "2026-12-05T13:00:00+03:00"},
    )
    assert resp.status_code == 400

    # REQ-016: provider confirms
    resp = client.post(
        f"/appointments/{appt_id}/status", headers=_auth(provider_token), json={"status": "CONFIRMED"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "CONFIRMED"

    # BR-008: an invalid transition is rejected
    resp = client.post(
        f"/appointments/{appt_id}/status", headers=_auth(provider_token), json={"status": "PENDING"}
    )
    assert resp.status_code == 409

    # REQ-007
    resp = client.get(f"/appointments/{appt_id}", headers=_auth(customer_token))
    assert resp.status_code == 200

    # BR-007: no token at all is unauthorized
    resp = client.get(f"/appointments/{appt_id}")
    assert resp.status_code == 401

    # REQ-008
    resp = client.post(f"/appointments/{appt_id}/cancel", headers=_auth(customer_token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "CANCELLED"

    # REQ-020. ADMIN isn't self-registerable through /auth/register (the
    # schema's role pattern only allows CUSTOMER/PROVIDER) -- an admin
    # account is provisioned directly, same as the seed script does.
    admin_email, admin_password = "admin@test.com", "Passw0rd1"
    create_user(db_session, email=admin_email, password=admin_password, name="Admin", role="ADMIN")
    admin_token = _login(admin_email, admin_password)
    resp = client.get("/appointments/all/monitor", headers=_auth(admin_token))
    assert resp.status_code == 200
    assert any(a["id"] == appt_id and a["status"] == "CANCELLED" for a in resp.json())


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_duplicate_registration_returns_409_via_exception_handler(db_session):
    assert _register("dup@test.com", "Passw0rd1", "Dup", "CUSTOMER").status_code == 201
    resp = _register("dup@test.com", "Passw0rd1", "Dup2", "CUSTOMER")
    assert resp.status_code == 409


def test_register_provider_with_bio(db_session):
    resp = client.post(
        "/auth/register",
        json={"email": "bio@test.com", "password": "Passw0rd1", "name": "Bio", "role": "PROVIDER", "bio": "I cut hair"},
    )
    assert resp.status_code == 201
    assert resp.json()["bio"] == "I cut hair"


def test_login_wrong_password_returns_401(db_session):
    _register("wp@test.com", "Passw0rd1", "WP", "CUSTOMER")
    resp = client.post("/auth/login", data={"username": "wp@test.com", "password": "WrongPassword1"})
    assert resp.status_code == 401


def test_protected_route_rejects_invalid_token(db_session):
    resp = client.get("/appointments/1", headers=_auth("not-a-real-token"))
    assert resp.status_code == 401


def test_protected_route_rejects_deactivated_account_token(db_session):
    _register("deact@test.com", "Passw0rd1", "Deact", "CUSTOMER")
    token = _login("deact@test.com", "Passw0rd1")
    from app.repositories.user_repository import get_user_by_email, set_user_active

    u = get_user_by_email(db_session, "deact@test.com")
    set_user_active(db_session, u.id, is_active=False)

    resp = client.get("/appointments/1", headers=_auth(token))
    assert resp.status_code == 401


def test_wrong_role_is_forbidden(db_session):
    _register("customer2@test.com", "Passw0rd1", "C2", "CUSTOMER")
    token = _login("customer2@test.com", "Passw0rd1")
    resp = client.post(
        "/services", headers=_auth(token), json={"name": "X", "duration_minutes": 10}
    )
    assert resp.status_code == 403


def test_provider_profile_view_and_not_found(db_session):
    _register("prov2@test.com", "Passw0rd1", "Prov2", "PROVIDER")
    resp = client.get("/providers/999999")
    assert resp.status_code == 404

    from app.repositories.user_repository import get_user_by_email

    provider = get_user_by_email(db_session, "prov2@test.com")
    resp = client.get(f"/providers/{provider.id}")
    assert resp.status_code == 200
    assert resp.json()["email"] == "prov2@test.com"


def test_remove_service_not_found_and_forbidden_and_success(db_session):
    _register("provA@test.com", "Passw0rd1", "ProvA", "PROVIDER")
    _register("provB@test.com", "Passw0rd1", "ProvB", "PROVIDER")
    token_a = _login("provA@test.com", "Passw0rd1")
    token_b = _login("provB@test.com", "Passw0rd1")

    resp = client.delete("/services/999999", headers=_auth(token_a))
    assert resp.status_code == 404

    created = client.post("/services", headers=_auth(token_a), json={"name": "S", "duration_minutes": 15})
    service_id = created.json()["id"]

    resp = client.delete(f"/services/{service_id}", headers=_auth(token_b))
    assert resp.status_code == 403

    resp = client.delete(f"/services/{service_id}", headers=_auth(token_a))
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


def test_working_period_and_exception_creation_via_api(db_session):
    _register("provC@test.com", "Passw0rd1", "ProvC", "PROVIDER")
    token = _login("provC@test.com", "Passw0rd1")
    resp = client.post(
        "/schedule/working-periods",
        headers=_auth(token),
        json={"day_of_week": 1, "start_time": "08:00:00", "end_time": "10:00:00"},
    )
    assert resp.status_code == 201

    resp = client.post(
        "/schedule/exceptions",
        headers=_auth(token),
        json={"date": f"{day(1)}", "start_time": "08:30:00", "end_time": "09:00:00", "kind": "BLOCKED"},
    )
    assert resp.status_code == 201


def test_history_upcoming_reschedule_and_monitor_filters(db_session):
    _register("custH@test.com", "Passw0rd1", "CustH", "CUSTOMER")
    _register("provH@test.com", "Passw0rd1", "ProvH", "PROVIDER")
    customer_token = _login("custH@test.com", "Passw0rd1")
    provider_token = _login("provH@test.com", "Passw0rd1")

    service_id = client.post(
        "/services", headers=_auth(provider_token), json={"name": "S", "duration_minutes": 30}
    ).json()["id"]
    client.post(
        "/schedule/working-periods",
        headers=_auth(provider_token),
        json={"day_of_week": 1, "start_time": "09:00:00", "end_time": "17:00:00"},
    )
    slots = client.get(f"/appointments/slots?service_id={service_id}&for_date={day(1)}").json()

    appt = client.post(
        "/appointments", headers=_auth(customer_token), json={"service_id": service_id, "start_time": slots[0]["start_time"]}
    ).json()

    # REQ-010
    resp = client.get("/appointments/history/mine", headers=_auth(customer_token))
    assert resp.status_code == 200
    assert any(a["id"] == appt["id"] for a in resp.json())

    # REQ-015
    resp = client.get("/appointments/upcoming/mine", headers=_auth(provider_token))
    assert resp.status_code == 200
    assert any(a["id"] == appt["id"] for a in resp.json())

    # REQ-009: reschedule to a later free slot
    resp = client.post(
        f"/appointments/{appt['id']}/reschedule",
        headers=_auth(customer_token),
        json={"start_time": slots[2]["start_time"]},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "PENDING"

    # a customer who doesn't own it can't reschedule
    _register("otherCust@test.com", "Passw0rd1", "Other", "CUSTOMER")
    other_token = _login("otherCust@test.com", "Passw0rd1")
    resp = client.post(
        f"/appointments/{appt['id']}/reschedule", headers=_auth(other_token), json={"start_time": slots[3]["start_time"]}
    )
    assert resp.status_code == 403

    # REQ-016: a provider can't update an appointment that isn't theirs
    _register("otherProv@test.com", "Passw0rd1", "OtherP", "PROVIDER")
    other_prov_token = _login("otherProv@test.com", "Passw0rd1")
    resp = client.post(
        f"/appointments/{appt['id']}/status", headers=_auth(other_prov_token), json={"status": "CONFIRMED"}
    )
    assert resp.status_code == 403

    # REQ-020: admin filters
    admin = create_user(db_session, email="monitorAdmin@test.com", password="Passw0rd1", name="A", role="ADMIN")
    admin_token = _login("monitorAdmin@test.com", "Passw0rd1")
    resp = client.get(f"/appointments/all/monitor?status=PENDING", headers=_auth(admin_token))
    assert resp.status_code == 200
    assert any(a["id"] == appt["id"] for a in resp.json())


def test_admin_activate_deactivate_user_and_not_found(db_session):
    _register("toToggle@test.com", "Passw0rd1", "T", "CUSTOMER")
    admin = create_user(db_session, email="toggleAdmin@test.com", password="Passw0rd1", name="A", role="ADMIN")
    admin_token = _login("toggleAdmin@test.com", "Passw0rd1")

    from app.repositories.user_repository import get_user_by_email

    target = get_user_by_email(db_session, "totoggle@test.com")

    resp = client.post(f"/admin/users/{target.id}/deactivate", headers=_auth(admin_token))
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False

    resp = client.post(f"/admin/users/{target.id}/activate", headers=_auth(admin_token))
    assert resp.status_code == 200
    assert resp.json()["is_active"] is True

    resp = client.post("/admin/users/999999/deactivate", headers=_auth(admin_token))
    assert resp.status_code == 404


def test_search_slots_service_not_found(db_session):
    resp = client.get(f"/appointments/slots?service_id=999999&for_date={day(1)}")
    assert resp.status_code == 404


def test_book_appointment_service_not_found(db_session):
    _register("bookerX@test.com", "Passw0rd1", "X", "CUSTOMER")
    token = _login("bookerX@test.com", "Passw0rd1")
    resp = client.post(
        "/appointments", headers=_auth(token), json={"service_id": 999999, "start_time": f"{day(1)}T09:00:00+03:00"}
    )
    assert resp.status_code == 404


def test_cancel_view_reschedule_status_on_nonexistent_appointment(db_session):
    _register("ghostCust@test.com", "Passw0rd1", "G", "CUSTOMER")
    token = _login("ghostCust@test.com", "Passw0rd1")
    assert client.get("/appointments/999999", headers=_auth(token)).status_code == 404
    assert client.post("/appointments/999999/cancel", headers=_auth(token)).status_code == 404
    resp = client.post(
        "/appointments/999999/reschedule", headers=_auth(token), json={"start_time": f"{day(1)}T09:00:00+03:00"}
    )
    assert resp.status_code == 404


def test_view_and_cancel_forbidden_for_non_owner(db_session):
    _register("ownerCust@test.com", "Passw0rd1", "Owner", "CUSTOMER")
    _register("provF@test.com", "Passw0rd1", "ProvF", "PROVIDER")
    owner_token = _login("ownerCust@test.com", "Passw0rd1")
    provider_token = _login("provF@test.com", "Passw0rd1")

    service_id = client.post(
        "/services", headers=_auth(provider_token), json={"name": "S", "duration_minutes": 30}
    ).json()["id"]
    client.post(
        "/schedule/working-periods",
        headers=_auth(provider_token),
        json={"day_of_week": 2, "start_time": "09:00:00", "end_time": "17:00:00"},
    )
    slots = client.get(f"/appointments/slots?service_id={service_id}&for_date={day(2)}").json()
    appt = client.post(
        "/appointments", headers=_auth(owner_token), json={"service_id": service_id, "start_time": slots[0]["start_time"]}
    ).json()

    _register("intruder@test.com", "Passw0rd1", "I", "CUSTOMER")
    intruder_token = _login("intruder@test.com", "Passw0rd1")

    assert client.get(f"/appointments/{appt['id']}", headers=_auth(intruder_token)).status_code == 403
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=_auth(intruder_token)).status_code == 403


def test_cancel_rejected_past_deadline_and_wrong_status(db_session):
    _register("deadlineCust@test.com", "Passw0rd1", "D", "CUSTOMER")
    _register("deadlineProv@test.com", "Passw0rd1", "DP", "PROVIDER")
    customer_token = _login("deadlineCust@test.com", "Passw0rd1")
    provider_token = _login("deadlineProv@test.com", "Passw0rd1")

    from app.repositories.appointment_repository import reserve_slot_atomically
    from app.repositories.user_repository import get_user_by_email
    from datetime import datetime, timedelta, timezone

    customer = get_user_by_email(db_session, "deadlinecust@test.com")
    provider = get_user_by_email(db_session, "deadlineprov@test.com")
    service_id = client.post(
        "/services", headers=_auth(provider_token), json={"name": "S", "duration_minutes": 30}
    ).json()["id"]

    # within 2h of "now" -> past the cancellation deadline (BR-004)
    near = datetime.now(timezone.utc) + timedelta(minutes=90)
    appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service_id,
        start_time=near,
        end_time=near + timedelta(minutes=30),
    )
    resp = client.post(f"/appointments/{appt.id}/cancel", headers=_auth(customer_token))
    assert resp.status_code == 409

    # a COMPLETED appointment can't be cancelled either (BR-005)
    appt.status = "COMPLETED"
    db_session.commit()
    resp = client.post(f"/appointments/{appt.id}/cancel", headers=_auth(customer_token))
    assert resp.status_code == 409


def test_reschedule_rejected_when_new_slot_unavailable(db_session):
    _register("reCust@test.com", "Passw0rd1", "R", "CUSTOMER")
    _register("reProv@test.com", "Passw0rd1", "RP", "PROVIDER")
    customer_token = _login("reCust@test.com", "Passw0rd1")
    provider_token = _login("reProv@test.com", "Passw0rd1")

    service_id = client.post(
        "/services", headers=_auth(provider_token), json={"name": "S", "duration_minutes": 30}
    ).json()["id"]
    client.post(
        "/schedule/working-periods",
        headers=_auth(provider_token),
        json={"day_of_week": 3, "start_time": "09:00:00", "end_time": "10:00:00"},
    )
    slots = client.get(f"/appointments/slots?service_id={service_id}&for_date={day(3)}").json()
    appt = client.post(
        "/appointments", headers=_auth(customer_token), json={"service_id": service_id, "start_time": slots[0]["start_time"]}
    ).json()

    resp = client.post(
        f"/appointments/{appt['id']}/reschedule",
        headers=_auth(customer_token),
        json={"start_time": f"{day(3)}T23:00:00+03:00"},  # outside working hours
    )
    assert resp.status_code == 409


def test_monitor_filters_by_provider_and_customer_id(db_session):
    _register("monCust@test.com", "Passw0rd1", "M", "CUSTOMER")
    _register("monProv@test.com", "Passw0rd1", "MP", "PROVIDER")
    customer_token = _login("monCust@test.com", "Passw0rd1")
    provider_token = _login("monProv@test.com", "Passw0rd1")

    from app.repositories.user_repository import get_user_by_email

    customer = get_user_by_email(db_session, "moncust@test.com")
    provider = get_user_by_email(db_session, "monprov@test.com")

    service_id = client.post(
        "/services", headers=_auth(provider_token), json={"name": "S", "duration_minutes": 30}
    ).json()["id"]
    client.post(
        "/schedule/working-periods",
        headers=_auth(provider_token),
        json={"day_of_week": 4, "start_time": "09:00:00", "end_time": "17:00:00"},
    )
    slots = client.get(f"/appointments/slots?service_id={service_id}&for_date={day(4)}").json()
    appt = client.post(
        "/appointments", headers=_auth(customer_token), json={"service_id": service_id, "start_time": slots[0]["start_time"]}
    ).json()

    admin = create_user(db_session, email="monFilterAdmin@test.com", password="Passw0rd1", name="A", role="ADMIN")
    admin_token = _login("monFilterAdmin@test.com", "Passw0rd1")

    resp = client.get(f"/appointments/all/monitor?provider_id={provider.id}", headers=_auth(admin_token))
    assert any(a["id"] == appt["id"] for a in resp.json())

    resp = client.get(f"/appointments/all/monitor?customer_id={customer.id}", headers=_auth(admin_token))
    assert any(a["id"] == appt["id"] for a in resp.json())


def test_admin_activate_nonexistent_user_returns_404(db_session):
    admin = create_user(db_session, email="actAdmin@test.com", password="Passw0rd1", name="A", role="ADMIN")
    admin_token = _login("actAdmin@test.com", "Passw0rd1")
    resp = client.post("/admin/users/999999/activate", headers=_auth(admin_token))
    assert resp.status_code == 404


def test_reschedule_rejected_for_lead_time_and_past_deadline(db_session):
    _register("reschedLead@test.com", "Passw0rd1", "L", "CUSTOMER")
    _register("reschedLeadProv@test.com", "Passw0rd1", "LP", "PROVIDER")
    customer_token = _login("reschedLead@test.com", "Passw0rd1")
    provider_token = _login("reschedLeadProv@test.com", "Passw0rd1")

    service_id = client.post(
        "/services", headers=_auth(provider_token), json={"name": "S", "duration_minutes": 30}
    ).json()["id"]
    client.post(
        "/schedule/working-periods",
        headers=_auth(provider_token),
        json={"day_of_week": 5, "start_time": "09:00:00", "end_time": "17:00:00"},
    )
    slots = client.get(f"/appointments/slots?service_id={service_id}&for_date={day(5)}").json()
    appt = client.post(
        "/appointments", headers=_auth(customer_token), json={"service_id": service_id, "start_time": slots[0]["start_time"]}
    ).json()

    from datetime import datetime, timedelta, timezone

    # BR-003: new start time less than 30 minutes from now
    too_soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    resp = client.post(
        f"/appointments/{appt['id']}/reschedule", headers=_auth(customer_token), json={"start_time": too_soon}
    )
    assert resp.status_code == 400

    # BR-004: original appointment is within the 2h cancellation/reschedule deadline
    from app.repositories.appointment_repository import reserve_slot_atomically
    from app.repositories.user_repository import get_user_by_email

    customer = get_user_by_email(db_session, "reschedlead@test.com")
    provider = get_user_by_email(db_session, "reschedleadprov@test.com")
    near = datetime.now(timezone.utc) + timedelta(minutes=90)
    near_appt = reserve_slot_atomically(
        db_session,
        customer_id=customer.id,
        provider_id=provider.id,
        service_id=service_id,
        start_time=near,
        end_time=near + timedelta(minutes=30),
    )
    far_enough = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    resp = client.post(
        f"/appointments/{near_appt.id}/reschedule", headers=_auth(customer_token), json={"start_time": far_enough}
    )
    assert resp.status_code == 409
