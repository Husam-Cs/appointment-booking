"""Builds the submission PDF. Runs the whole suite first, so every "Actual output",
Pass/Fail value and coverage number comes from that run.

Usage: DATABASE_URL=... python -m tools.make_report report.pdf
"""
import html
import json
import os
import re
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

from app.main import app
from tests.report_cases import CASES

# id: (name, actor, modules, web route, API endpoint, scenario, given, when, then)
REQS = [
 ("Customer Registration", "Customer", "services/auth_service.py, repositories/user_repository.py, routers/auth.py, routers/web.py", "POST /register", "POST /auth/register",
  "A new customer registers with valid information", "the user provides a unique email, a name and a password of 8+ characters with a letter and a digit", "the registration request is submitted", 'the system creates an account with role "CUSTOMER"'),
 ("Customer Login", "Customer", "auth/service.py, auth/jwt.py, auth/dependencies.py, routers/auth.py, routers/web.py", "POST /login", "POST /auth/login",
  "Registered customer logs in with correct credentials", "a customer account exists and is active", "the customer submits the correct email and password", "the system authenticates the customer and issues a JWT token"),
 ("Browse Services", "Customer / Guest", "services/listing_service.py, repositories/service_repository.py, routers/services.py, routers/web.py", "GET /", "GET /services",
  "Visitor browses the active service catalog", "there are services in the system", "the visitor requests the service list", "the system returns only active services"),
 ("View Provider Profile", "Customer / Guest", "services/listing_service.py, routers/services.py, routers/web.py", "GET /provider-profile/{provider_id}", "GET /providers/{provider_id}",
  "Customer views an active provider's profile", "a provider account is active", "the customer requests that provider's profile", "the system shows the provider's bio, services and working hours"),
 ("Search Available Slots", "Customer / Guest", "services/slot_service.py, routers/appointments.py, routers/web.py", "GET /provider-profile/{provider_id}", "GET /appointments/slots",
  "Customer searches for open slots on a given day", "the provider has working hours for that day", "the customer searches for slots for a service and day", "the system returns the slots not blocked by exceptions or bookings"),
 ("Book Appointment", "Customer", "services/lead_time_service.py, services/slot_service.py, repositories/appointment_repository.py, routers/appointments.py, routers/web.py", "POST /customer/book", "POST /appointments",
  "Customer books an available slot", "the customer is logged in and the slot is available", "the customer submits a booking", 'the system creates an appointment with status "PENDING"'),
 ("View Booking Details", "Customer", "services/authorization_service.py, routers/appointments.py, routers/web.py", "GET /customer/dashboard", "GET /appointments/{appointment_id}",
  "Customer views one of their appointments", "the appointment belongs to the logged-in customer", "the customer requests its details", "the system returns the appointment information"),
 ("Cancel Appointment", "Customer", "services/cancellation_service.py, services/lifecycle_service.py, routers/appointments.py, routers/web.py", "POST /customer/appointments/{appointment_id}/cancel", "POST /appointments/{appointment_id}/cancel",
  "Customer cancels within the allowed window", "the appointment starts more than 2 hours from now", "the customer requests cancellation", 'the status becomes "CANCELLED"'),
 ("Reschedule Appointment", "Customer", "services/lifecycle_service.py, services/cancellation_service.py, services/lead_time_service.py, repositories/appointment_repository.py, routers/appointments.py, routers/web.py", "POST /customer/appointments/{appointment_id}/reschedule", "POST /appointments/{appointment_id}/reschedule",
  "Customer reschedules to a new available slot", "the appointment can still be changed and the new slot is free", "the customer submits the new time", "the same appointment moves to the new time"),
 ("View Booking History", "Customer", "services/listing_service.py, routers/appointments.py, routers/web.py", "GET /customer/dashboard", "GET /appointments/history/mine",
  "Customer views all of their appointments", "the customer has appointments", "the customer requests the booking history", "the system returns all of them, newest first"),
 ("Provider Registration / Profile Setup", "Service Provider", "services/auth_service.py, repositories/user_repository.py, routers/auth.py, routers/web.py", "POST /register", "POST /auth/register",
  "A new service provider registers", "the user provides valid details and a bio", "the registration request is submitted", 'the system creates an account with role "PROVIDER"'),
 ("Create / Manage Service", "Service Provider", "services/catalog_service.py, repositories/service_repository.py, routers/services.py, routers/web.py", "POST /provider/services", "POST /services",
  "Provider adds or deactivates a service", "the provider is logged in", "the provider submits a valid service or deactivates an unused one", "the service catalog is updated"),
 ("Define Working Hours", "Service Provider", "services/slot_service.py, repositories/schedule_repository.py, routers/schedule.py, routers/web.py", "POST /provider/working-hours", "POST /schedule/working-periods",
  "Provider sets working hours for a weekday", "the provider has no overlapping hours on that day", "the provider submits start and end times", "the system stores the working period"),
 ("Manage Availability Exceptions", "Service Provider", "services/slot_service.py, repositories/schedule_repository.py, routers/schedule.py, routers/web.py", "POST /provider/exceptions", "POST /schedule/exceptions",
  "Provider blocks a time range", "the provider is logged in", "the provider marks a time range as BLOCKED", "it is saved if no active booking conflicts, otherwise it is rejected"),
 ("View Upcoming Appointments", "Service Provider", "services/listing_service.py, routers/appointments.py, routers/web.py", "GET /provider/dashboard", "GET /appointments/upcoming/mine",
  "Provider views future appointments", "the provider has appointments", "the provider requests the list", "only their future active appointments are returned, soonest first"),
 ("Update Appointment Status", "Service Provider", "services/status_service.py, repositories/appointment_repository.py, routers/appointments.py, routers/web.py", "POST /provider/appointments/{appointment_id}/status", "POST /appointments/{appointment_id}/status",
  "Provider confirms and completes an appointment", 'the appointment status is "PENDING"', 'the provider sets "CONFIRMED" and later "COMPLETED"', "the status follows the allowed state machine"),
 ("Manage User Accounts", "Administrator", "services/admin_service.py, repositories/user_repository.py, routers/admin.py, routers/web.py", "POST /admin/dashboard/users/{user_id}/deactivate", "POST /admin/users/{user_id}/deactivate",
  "Admin deactivates a customer account", "the admin is logged in and the account is active", "the admin deactivates the account", "the account cannot log in and its history is kept"),
 ("Manage Provider Accounts", "Administrator", "services/admin_service.py, repositories/user_repository.py, routers/admin.py, routers/web.py", "POST /admin/dashboard/users/{user_id}/activate", "POST /admin/users/{user_id}/activate",
  "Admin suspends a provider account", "the admin is logged in and the provider is active", "the admin suspends the provider", "the provider cannot log in and the profile is hidden"),
 ("Manage Service Catalog (Oversight)", "Administrator", "services/catalog_service.py, repositories/service_repository.py, routers/services.py, routers/web.py", "POST /admin/services/{service_id}/deactivate", "DELETE /services/{service_id}",
  "Admin deactivates a service", "the service has no active appointments", "the admin deactivates it", "it no longer appears in the catalog"),
 ("Monitor System Appointments", "Administrator", "services/authorization_service.py, routers/appointments.py, routers/web.py", "GET /admin/dashboard", "GET /appointments/all/monitor",
  "Admin views and filters all appointments", "appointments exist", "the admin requests the system-wide list", "matching appointments from every provider are returned"),
]
TABLES = [("EP", "Equivalent partition test cases"), ("BVA", "2-BVA test cases"),
          ("ST", "Statement coverage test cases"), ("BR", "Branch coverage test cases")]
e = html.escape


def table(head, rows):
    cells = lambda tag, row: "<tr>" + "".join(f"<{tag}>{e(str(c))}</{tag}>" for c in row) + "</tr>"
    return f"<table><thead>{cells('th', head)}</thead>{''.join(cells('td', r) for r in rows)}</table>"


def run_suite(tmp):
    results, cov = f"{tmp}/results.jsonl", f"{tmp}/cov.json"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--cov=app", "--cov-branch",
         f"--cov-report=json:{cov}", "--cov-report=term-missing", "-v"],
        env={**os.environ, "REPORT_RESULTS": results}, capture_output=True, text=True)
    open("coverage_report.txt", "w").write(done.stdout)
    if done.returncode:
        sys.exit("tests failed, no report written; see coverage_report.txt")
    actual = {r["id"]: r["actual"] for r in map(json.loads, open(results))}
    passed = int(re.search(r"(\d+) passed", done.stdout).group(1))
    return actual, json.load(open(cov)), passed


def build(actual, cov, passed):
    routes = {f"{m.upper()} {path}" for path, ops in app.openapi()["paths"].items() for m in ops}
    missing = [r for req in REQS for r in req[3:5] if r not in routes]
    assert not missing, f"route table names routes the app does not have: {missing}"

    t = cov["totals"]
    body = [
        "<p class=kicker>Jordan University of Science and Technology - SE 430 Software Testing (Fall 2026-2027)</p>",
        "<h1>Appointment Booking System: Requirements, Black-Box and White-Box Testing Report</h1>",
        "<p>Student: Husam Ahmad Alzou'bi, ID 158032</p>",
        "<p>Instructor: Dr. Raed Shatnawi. GitHub: <a href='https://github.com/Husam-Cs/appointment-booking'>https://github.com/Husam-Cs/appointment-booking</a></p>",
        "<p>Stack: Python, FastAPI, SQLAlchemy, PostgreSQL 16 (btree_gist exclusion constraint), Jinja2, JWT, Pytest, pytest-cov.</p>",
        "<h2>1. Results</h2>",
        table(["Metric", "Value"], [
            ["Requirements with test tables", f"{len(REQS)} / {len(REQS)}"],
            ["Pytest tests passed", f"{passed} / {passed}"],
            ["Statement coverage", f"{t['covered_lines']} / {t['num_statements']} ({100 * t['covered_lines'] / t['num_statements']:.1f}%)"],
            ["Branch coverage", f"{t['covered_branches']} / {t['num_branches']} ({100 * t['covered_branches'] / t['num_branches']:.1f}%)"]]),
        "<p>Every row in the tables below is one Pytest test whose id is the Test Case ID "
        "(tests/report_cases.py, run by tests/test_report_cases.py). Actual output is the value that test returned. "
        "Coverage is measured over the whole suite, including the other unit and integration tests.</p>",
        table(["Module", "Statements", "Missed", "Branches", "Partial", "Cover"], [
            [name, s["num_statements"], s["missing_lines"], s["num_branches"], s["num_partial_branches"], s["percent_covered_display"] + "%"]
            for name, s in ((n, f["summary"]) for n, f in sorted(cov["files"].items()))]),
        "<h2>2. Requirements Traceability Matrix</h2>",
        table(["REQ", "Requirement", "Web route", "API endpoint", "Test Case IDs"], [
            [f"REQ-{i:03}", r[0], r[3], r[4], ", ".join(c[0] for c in CASES if f"-{i:03}-" in c[0])]
            for i, r in enumerate(REQS, 1)]),
        "<h2>3. Requirements and Test Cases</h2>",
    ]
    for i, (name, actor, modules, _web, _api, scenario, given, when, then) in enumerate(REQS, 1):
        body.append(f"<h3>Requirement #{i} (REQ-{i:03}): {e(name)}</h3><p><b>Actor:</b> {actor}<br><b>Modules:</b> {e(modules)}</p>")
        body.append(f"<pre>Feature: {e(name)}\n  Scenario: {e(scenario)}\n    Given {e(given)}\n    When {e(when)}\n    Then {e(then)}</pre>")
        for n, (prefix, title) in enumerate(TABLES, 1):
            white = prefix in ("ST", "BR")
            head = ["Test Case ID", "Input condition", "Input", "Actual output", "Expected output"] + ["Pass/Fail"] * white
            rows = [[cid, cond, inp, actual[cid], exp] + (["Pass" if actual[cid] == exp else "Fail"] if white else [])
                    for cid, cond, inp, exp, _ in CASES if cid.startswith(f"{prefix}-{i:03}-")]
            assert rows, f"REQ-{i:03} has no {prefix} rows"
            body.append(f"<h4>Table {i}-{n}: {title}</h4>" + table(head, rows))
    body.append("<h2>Appendix: How to run</h2><pre>pip install -r requirements.txt\n"
                "export DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@localhost/se430_appointment\n"
                "pytest --cov=app --cov-branch --cov-report=term-missing -v\n"
                "export DEMO_CUSTOMER_PASSWORD=... DEMO_ADMIN_PASSWORD=...\n"
                "python seed.py\nuvicorn app.main:app</pre>"
                "<p>The test suite drops and recreates all tables. Point it at a test database, not at demo data.</p>")
    css = ("body{font:10pt 'DejaVu Sans',sans-serif;color:#111}h1{font-size:18pt}h2{font-size:14pt}h3{font-size:12pt;margin-top:18pt}"
           "h4{font-size:10pt;margin:10pt 0 4pt;break-after:avoid}h2,h3,pre{break-after:avoid;break-inside:avoid}"
           "table{border-collapse:collapse;width:100%;font-size:8pt}td,th{border:1px solid #888;padding:3px 5px;"
           "text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#e8e8e8}thead{display:table-header-group}"
           "tr{break-inside:avoid}pre{background:#f4f4f4;padding:8px;font-size:8.5pt;white-space:pre-wrap}.kicker{color:#555}th:last-child,td:first-child{white-space:nowrap}")
    return f"<!doctype html><meta charset=utf-8><style>{css}</style>{''.join(body)}"


def main(out):
    with tempfile.TemporaryDirectory() as tmp:
        document = build(*run_suite(tmp))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(document)
        page.pdf(path=out, format="A4", margin={"top": "15mm", "bottom": "15mm", "left": "12mm", "right": "12mm"},
                 display_header_footer=True, header_template="<span></span>",
                 footer_template="<div style='font-size:8px;width:100%;text-align:center'>"
                                 "Page <span class=pageNumber></span> of <span class=totalPages></span></div>")
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1])
