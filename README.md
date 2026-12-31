# SE430 Appointment Booking System

FastAPI + Postgres appointment booking system for SE430 (Software Testing), JUST, Fall 2026-2027.
Covers REQ-001 through REQ-020 and BR-001 through BR-014, both as a JSON API and as a
server-rendered Jinja2 web UI, with pytest/Coverage.py evidence.

## 1. Prerequisites

- Python 3.11+
- PostgreSQL 16 with the `btree_gist` extension (required for the BR-002 EXCLUDE constraint
  that blocks overlapping appointments at the database level)

## 2. Install

```bash
pip install -r requirements.txt
```

## 3. Database setup

Create the database and user, then enable `btree_gist`:

```sql
CREATE USER se430 WITH PASSWORD 'se430pass';
CREATE DATABASE se430_appointment OWNER se430;
\c se430_appointment
CREATE EXTENSION IF NOT EXISTS btree_gist;
```

## 4. Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | no (has a dev default) | SQLAlchemy URL, e.g. `postgresql+psycopg2://se430:se430pass@localhost:5432/se430_appointment` |
| `JWT_SECRET` | recommended for any real deployment | signs login tokens; falls back to a fixed dev value otherwise |
| `DEMO_CUSTOMER_PASSWORD` | yes, to run `seed.py` | password for the seeded demo customer account |
| `DEMO_ADMIN_PASSWORD` | yes, to run `seed.py` | password for the seeded demo admin account |

## 5. Seed demo accounts and sample providers

```bash
DEMO_CUSTOMER_PASSWORD=... DEMO_ADMIN_PASSWORD=... python3 seed.py
```

Also adds sample providers in seven departments (they log in with the demo customer password)
and upgrades databases created before departments existed. Idempotent: re-running it reports "already exists, skipping" instead of failing.

## 6. Run the app

```bash
uvicorn app.main:app --reload
```

- JSON API + Swagger docs: http://localhost:8000/docs
- Web UI (Jinja2 pages, cookie-based login): http://localhost:8000/

## 7. Run tests + coverage

```bash
pytest --cov=app --cov-branch --cov-report=term-missing -v
```

Integration tests use the real Postgres database above (tables are dropped/recreated per test
by `tests/conftest.py`), so never point them at data you want to keep.


## 8. Rebuild the submission PDF

```bash
pip install playwright && playwright install chromium
python -m tools.make_report report.pdf
```
