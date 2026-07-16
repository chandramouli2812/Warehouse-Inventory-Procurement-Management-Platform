# Warehouse Inventory & Procurement Management Platform

A FastAPI backend for managing warehouses, inventory, suppliers, purchase orders,
stock transfers, and procurement workflows — with JWT auth, role-based
authorization, Redis caching, Celery background jobs, and WebSocket
notifications.

## 1. Tech Stack

| Layer            | Technology              |
|-------------------|--------------------------|
| API Framework      | FastAPI                 |
| Database           | PostgreSQL + SQLAlchemy |
| Migrations         | Alembic                 |
| Auth               | JWT (access + refresh)  |
| Caching            | Redis                   |
| Background Jobs    | Celery + Celery Beat    |
| Real-time          | WebSockets              |
| Docs               | Swagger / OpenAPI (auto at `/docs`) |
| Tests              | Pytest + SQLite in-memory |
| Containerization   | Docker / Docker Compose |

## 2. Project Structure

```
warehouse-platform/
├── app/
│   ├── main.py              # FastAPI app, router wiring, CORS
│   ├── config.py            # Settings (env-driven)
│   ├── database.py          # SQLAlchemy engine/session
│   ├── security.py          # Password hashing, JWT issuing/verification
│   ├── deps.py               # get_current_user, require_roles()
│   ├── models.py             # All SQLAlchemy ORM models + enums
│   ├── schemas.py            # All Pydantic request/response models
│   ├── redis_client.py       # Cache get/set/delete helpers
│   ├── websocket_manager.py  # Connection manager + safe_broadcast()
│   ├── celery_app.py         # Celery app + beat schedule
│   ├── tasks.py               # Background jobs (alerts, reports, reconciliation)
│   └── routers/
│       ├── auth.py
│       ├── warehouses.py
│       ├── suppliers.py
│       ├── products.py
│       ├── inventory.py
│       ├── purchase_orders.py
│       ├── transfers.py
│       ├── alerts.py
│       ├── analytics.py
│       └── websockets.py
├── alembic/                  # Migration environment
├── tests/                    # Pytest suite
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

## 3. Role-Based Authorization

Roles are enforced via the `require_roles(*roles)` FastAPI dependency, checked
against the JWT's embedded role claim on every protected route.

| Role                 | Key Permissions |
|-----------------------|------------------|
| `super_admin`          | Full access: warehouses, users, suppliers, all reports, analytics |
| `warehouse_manager`    | Inventory management, create POs, approve transfers, receive goods |
| `inventory_staff`      | Add/update stock, create transfer requests, view assigned warehouse |
| `procurement_officer`  | Manage suppliers, create/approve POs, track deliveries |

## 4. Core Workflows

### 4.1 Authentication
```
POST /auth/register        → create user (role assigned at signup)
POST /auth/login           → returns access_token (30 min) + refresh_token (7 days)
POST /auth/refresh         → exchanges a valid refresh token for a new pair
POST /auth/reset-password/request → issues a reset token (would be emailed in prod)
POST /auth/reset-password  → consumes token, sets new password
```
All protected endpoints expect `Authorization: Bearer <access_token>`.

### 4.2 Inventory Movement
`stock-in` / `stock-out` / `adjust` all:
1. Validate the product/warehouse.
2. Mutate the `inventory` row (creating it if it doesn't exist yet).
3. Write an immutable `inventory_transactions` ledger row (audit trail).
4. Invalidate the `dashboard:*` Redis cache keys.
5. Broadcast an `inventory_updated` event over `/ws/inventory`.

`GET /inventory/history` replays the ledger — this is also what the nightly
`reconcile_inventory` Celery task uses to detect drift between the ledger and
the live `available_quantity` value.

### 4.3 Purchase Order Lifecycle
```
draft → pending_approval → approved → ordered → partially_received/completed
                                              ↘ cancelled
```
- `POST /purchase-orders` — created in `pending_approval`, computes `total_amount`
  from line items.
- `POST /purchase-orders/{id}/approve` — `procurement_officer` or `super_admin`
  only; broadcasts `purchase_order_approved`.
- `POST /purchase-orders/{id}/receive` — Goods Receipt endpoint. Supports
  **partial receipt** (received_quantity ≤ remaining ordered_quantity) and a
  **quality_passed** flag per line item; only items that pass QC are added to
  stock. Automatically:
  - updates `inventory.available_quantity`,
  - records a `PO_RECEIPT` transaction referencing the PO number,
  - flips PO status to `partially_received` or `completed`,
  - invalidates dashboard cache and broadcasts `stock_received`.

### 4.4 Stock Transfer Lifecycle
```
requested → approved (stock deducted from source, now in_transit) → received (stock added to destination)
         ↘ rejected
```
Stock is deducted from the source warehouse at **approval** time (not at
request time) and only credited to the destination at **receive** time, so
in-transit stock isn't double-counted or falsely available at either
warehouse.

### 4.5 Low Stock / Alerting
The Celery task `check_low_stock_alerts` runs on a schedule (default every 30
minutes, configurable via `LOW_STOCK_CHECK_INTERVAL_MINUTES`) and scans every
`inventory` row against `product.reorder_level`, producing one open alert per
(product, warehouse, alert_type) combination:
- `out_of_stock` — quantity ≤ 0
- `low_stock` — quantity ≤ reorder_level
- `overstock` — quantity > 10x reorder_level
- `expired` — separate daily task (`check_expired_products`) checks batch
  `expiry_date` values.

Alerts are acknowledged via `PUT /alerts/{id}/acknowledge` and surfaced live
over `/ws/alerts`.

### 4.6 Background Jobs (Celery Beat schedule)
| Task | Schedule | Purpose |
|------|----------|---------|
| `check_low_stock_alerts` | every N min | Generate stock alerts |
| `check_expired_products` | daily 01:00 | Flag expired batches |
| `generate_daily_inventory_report` | daily 02:00 | Cache a value/health snapshot in Redis |
| `calculate_supplier_performance` | daily 03:00 | Rate suppliers from PO completion history |
| `reconcile_inventory` | daily 04:00 | Diff ledger vs live quantities, report mismatches |

### 4.7 Real-Time Notifications (WebSockets)
| Channel | Events |
|---------|--------|
| `/ws/inventory` | `inventory_updated`, `stock_received` |
| `/ws/alerts` | `low_stock_alert` |
| `/ws/transfers` | `purchase_order_approved`, `transfer_approved` |

Broadcasts are fire-and-forget via `safe_broadcast()`, which no-ops quietly if
there's no running event loop (keeps sync test clients and Celery workers safe).

### 4.8 Redis Caching Strategy
- `dashboard:summary`, `dashboard:inventory` — analytics responses, 120s TTL.
- Any inventory mutation (stock in/out/adjust, PO receipt, transfer approve/receive)
  calls `cache_delete_pattern("dashboard:*")` to invalidate stale aggregates.
- `reports:daily:<date>` — the Celery-generated daily snapshot, 48h TTL.

## 5. REST API Overview
See the full interactive spec at **`/docs`** (Swagger UI) or **`/redoc`** once
running. All routes listed in the original spec are implemented:
auth, warehouses, suppliers, products, inventory, purchase-orders, transfers,
alerts, analytics, plus the three WebSocket endpoints.

## 6. Quickstart: Local (SQLite, no Docker, no Postgres, no Redis)

This is the fastest way to run the project if you don't have Docker/Postgres
installed. The app defaults to a local SQLite file (`warehouse.db`) and Redis
caching/Celery become fully optional — the app just skips them if they're not
running.

```powershell
cd warehouse-platform
python -m venv venv
venv\Scripts\activate          # on Windows
# source venv/bin/activate     # on macOS/Linux

pip install -r requirements.txt
copy .env.example .env         # or: cp .env.example .env

python -m uvicorn app.main:app --reload
```
Open **http://localhost:8000/docs**. A `warehouse.db` SQLite file will be
created automatically in the project folder on first run — no database setup
needed.

**What you lose without Redis/Celery running:** the analytics dashboard just
recomputes on every request instead of being cached, and the scheduled
background jobs (low-stock scan, expiry check, daily report, supplier
scoring, reconciliation) won't run automatically — you can still trigger the
same logic manually, or add Redis later with zero code changes (see below).

**Adding Redis/Celery back later** (optional, once you have Docker or a
local Redis install): just start Redis and point `REDIS_URL` /
`CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` in `.env` at it, then run
`celery -A app.celery_app.celery_app worker --loglevel=info` and
`celery -A app.celery_app.celery_app beat --loglevel=info` in separate
terminals — no code changes needed.

**Switching to Postgres later**: just change `DATABASE_URL` in `.env` to a
`postgresql://...` URL — `database.py` only adds SQLite-specific connection
args when the URL starts with `sqlite`, everything else is backend-agnostic.

## 7. Running with Docker (Postgres + Redis + Celery, full stack)

```bash
cp .env.example .env      # adjust JWT_SECRET_KEY etc.
docker compose up --build
```
This starts: `db` (Postgres), `redis`, `api` (FastAPI on :8000), `celery_worker`,
and `celery_beat`.

- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/

Apply migrations (first run, or after model changes):
```bash
docker compose exec api alembic revision --autogenerate -m "init"
docker compose exec api alembic upgrade head
```
(Note: `app/main.py` also calls `Base.metadata.create_all()` on startup for
convenience in dev; use Alembic exclusively in production.)

## 8. Running Without Docker (Postgres instead of SQLite)

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
# Start Postgres and Redis locally, then:
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/warehouse_db
uvicorn app.main:app --reload

# In separate terminals:
celery -A app.celery_app.celery_app worker --loglevel=info
celery -A app.celery_app.celery_app beat --loglevel=info
```

## 9. Running Tests

```bash
pip install -r requirements.txt
pytest -v
```
Tests run against an in-memory SQLite database (no Postgres/Redis/Celery
required) and cover:
- Registration, login, refresh tokens, role-based authorization
- Stock in / stock out / insufficient-stock rejection / transaction ledger
- Purchase order creation → approval → full & partial goods receipt
- Stock transfer full lifecycle + insufficient-stock rejection
- Alert listing and acknowledgement

## 10. Bonus Features Implemented
- **Barcode generation** — every product gets a Code128 barcode value on
  creation (`app/routers/products.py`), with graceful fallback if the imaging
  backend isn't available.
- **Redis caching** — dashboard/analytics endpoints, invalidated on writes.
- **Docker Compose** — full stack: Postgres, Redis, API, Celery worker, Celery beat.
- **Search & filters** — implemented via query params on list endpoints
  (`search`, `category`, `status`, `warehouse_id`, `supplier_id`, etc.).

## 11. Not Included / Extension Points
To keep this deliverable focused and runnable, a few bonus items are stubbed
as clear extension points rather than fully built out:
- **Inventory forecasting** — `reconcile_inventory` and the transaction
  ledger give you the historical movement data needed; a forecasting model
  (e.g. moving average or exponential smoothing) can be added as a new Celery
  task reading from `inventory_transactions`.
- **Email notifications** — hook an SMTP/SES call into `tasks.py` where alerts
  and PO approvals are generated.
- **CSV import** — add a `POST /products/import` endpoint using `pandas.read_csv`
  on an uploaded `UploadFile`, reusing the existing `ProductCreate` schema for
  row validation.
- **Postman collection / architecture diagrams** — the OpenAPI schema at
  `/openapi.json` can be imported directly into Postman to generate a
  collection; diagrams are best generated from the actual deployed schema.
