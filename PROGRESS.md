# StayOS progress
Status: T01–T16 completed (MVP implementation and local/cloud-infra verification complete; external PaaS dashboard provisioning documented as user release step).
Next task: None (MVP T01–T16 complete; ready for pilot review & hosted deployment).

## Session log

### T01 — Bootstrap (cloud-hosted Supabase + Upstash)
- Task ID: T01
- Status: done
- Files changed: `.gitignore`, `.env.example`, `compose.yaml`, `README.md`, `backend/requirements.txt`, `backend/app/core/__init__.py`, `backend/app/core/config.py`, `backend/app/core/connections.py`, `backend/app/main.py`, `backend/scripts/verify_cloud_infra.py`, `backend/tests/test_health.py`, `frontend/*`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe scripts/verify_cloud_infra.py`: passed (`PostgreSQL 17.12`, extensions `{'btree_gist': 'public', 'vector': 'public'}`, `pgvector` cast OK, Upstash Redis `PING`/`SET`/`GET`/`DEL` + `Pub/Sub` OK).
  - `TEST_DB` (`check_postgres_ready(normalized_test_database_url)`): `(True, ['btree_gist', 'vector'], None)`.
  - `GET /health`: `200 {'status': 'ok'}`.
  - `GET /health/ready`: `200 {'status': 'ready', 'postgres': 'ok', 'extensions': ['btree_gist', 'vector'], 'missing_extensions': [], 'redis': 'ok'}`.
  - `frontend`: `npm run build` and `npm run typecheck` exited `0` (verified in prior T01 run).
- Decisions / blockers:
  - Using Supabase Session Pooler (`:5432`, `sslmode=require`) and Upstash Redis (`rediss://` TLS) instead of local Docker Desktop.
- Concepts learned: Liveness vs readiness probes, TLS/SSL URL normalization, cloud Session Pooler vs Transaction Pooler behavior.
- Next task: T02 (completed below).

### T02 — Database infrastructure
- Task ID: T02
- Status: done
- Files changed:
  - `backend/requirements.txt` (added `alembic==1.20.1`, `Mako==1.4.3`, `MarkupSafe==3.0.4`)
  - `backend/alembic.ini`
  - `backend/alembic/env.py`
  - `backend/alembic/script.py.mako`
  - `backend/alembic/versions/0001_initial_hotels_room_types_rooms.py`
  - `backend/app/db/__init__.py`
  - `backend/app/db/base.py`
  - `backend/app/db/session.py`
  - `backend/app/db/seed.py`
  - `backend/app/modules/__init__.py`
  - `backend/app/modules/hotels/__init__.py`
  - `backend/app/modules/hotels/models.py`
  - `backend/tests/test_db_t02.py`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `9 passed, 1 warning in 45.06s` (3 T02 live tests on `TEST_DATABASE_URL`: empty-DB `alembic upgrade head` + `downgrade base` round-trip, double-seed idempotency `1/2/12` -> `0/0/0`, and 6 DB constraint/cross-tenant FK tests; plus 6 T01 unit tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head` (on dev `DATABASE_URL`): applied `0001`; `alembic current` reports `0001 (head)`.
  - `backend\.venv\Scripts\python.exe -m app.db.seed` (on dev `DATABASE_URL`): first invocation hit a transient Supabase `OperationalError` (`server closed the connection unexpectedly` during initial dialect handshake); re-run created `{'hotels_created': 1, 'room_types_created': 2, 'rooms_created': 12}`, and subsequent run returned `{'hotels_created': 0, 'room_types_created': 0, 'rooms_created': 0}`.
- Decisions / blockers:
  - Enforced cross-tenant isolation at the schema level with composite unique `(id, hotel_id)` on `room_types` and composite FK `(type_id, hotel_id) -> room_types(id, hotel_id)` on `rooms`.
  - Passed `database_url` via `config.attributes` in `alembic/env.py` to avoid `ConfigParser` `%` interpolation errors on URL-encoded passwords.
- Concepts learned: DeclarativeBase naming conventions, SQLAlchemy 2 sync `sessionmaker` + FastAPI `get_db`, Alembic online migrations, composite FKs for multi-tenant isolation, idempotent seeding.
- Next task: T03 — Authentication and tenancy (completed below).

### T03 — Authentication and tenancy
- Task ID: T03
- Status: done
- Files changed:
  - `.env.example`
  - `backend/requirements.txt` (added `PyJWT==2.15.1`, `cryptography==51.0.1`, `cffi==2.1.1`, `pycparser==3.12`)
  - `backend/app/core/config.py`, `backend/app/core/errors.py`, `backend/app/main.py`
  - `backend/app/db/seed.py` (controlled `--owner-user-id` / `SEED_OWNER_AUTH_USER_ID` owner onboarding)
  - `backend/alembic/env.py`, `backend/alembic/versions/0002_add_memberships.py`
  - `backend/app/modules/auth/__init__.py`, `backend/app/modules/auth/models.py`, `backend/app/modules/auth/jwt.py`, `backend/app/modules/auth/schemas.py`, `backend/app/modules/auth/service.py`, `backend/app/modules/auth/dependencies.py`, `backend/app/modules/auth/router.py`
  - `backend/app/modules/hotels/schemas.py`, `backend/app/modules/hotels/service.py`, `backend/app/modules/hotels/router.py`
  - `backend/tests/test_db_t02.py`, `backend/tests/test_auth_t03.py`
  - `frontend/lib/api.ts`, `frontend/app/page.tsx`, `frontend/app/login/page.tsx`, `frontend/app/owner/rooms/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `12 passed, 1 warning in 108.38s` (JWT sig/exp/iss/aud/alg-confusion tests, 401 error envelope with `request_id`, staff role matrix, idempotent owner onboarding, cross-tenant 404 isolation, plus all T01 & T02 tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0001 -> 0002, add memberships` on dev `DATABASE_URL`.
  - `cd frontend; npm run typecheck`: exited `0`.
  - `cd frontend; npm run build`: exited `0` (routes `/`, `/_not-found`, `/login`, `/owner/rooms`).
- Decisions / blockers:
  - Separated asymmetric JWKS (`ES256`/`ES384`/`RS256`) from `HS256` verification to prevent algorithm-confusion attacks.
  - Non-members receive `404` on `/api/v1/hotels/{hotel_id}/*` to avoid leaking existence of other tenants' hotel IDs, while in-tenant unauthorized roles receive `403`.
- Concepts learned: Authentication (JWT signature/issuer/audience/expiry) vs authorization (RBAC + tenant membership), algorithm confusion defense, structured `{code, message, request_id}` errors, controlled onboarding.
- Next task: T04 — Reservations (completed below).

### T04 — Reservations
- Task ID: T04
- Status: done
- Files changed:
  - `backend/alembic/env.py`, `backend/alembic/versions/0003_add_guests_and_reservations.py`
  - `backend/app/main.py`
  - `backend/app/modules/reservations/__init__.py`, `backend/app/modules/reservations/models.py`, `backend/app/modules/reservations/schemas.py`, `backend/app/modules/reservations/service.py`, `backend/app/modules/reservations/router.py`
  - `backend/tests/test_db_t02.py`, `backend/tests/test_auth_t03.py`, `backend/tests/test_reservations_t04.py`
  - `frontend/app/page.tsx`, `frontend/app/booking/[slug]/page.tsx`, `frontend/app/staff/reservations/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `14 passed, 1 warning in 157.65s` (public availability capacity & `out_of_service` filtering, `Idempotency-Key` replay & payload mismatch `409`, overlapping `409` rejection, adjacent `[)` half-open acceptance, immutable `nightly_rate_snapshot`, `owner`/`reception` vs `kitchen` vs cross-tenant `404` cancel checks, `cancelled` freeing dates, and 2-connection `ThreadPoolExecutor` + `Barrier(2)` concurrency tests at both DB exclusion and service levels; plus all T01–T03 tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0002 -> 0003, add guests and reservations` on dev `DATABASE_URL`.
  - `cd frontend; npm run typecheck`: exited `0`.
  - `cd frontend; npm run build`: exited `0` (routes `/`, `/_not-found`, `/booking/[slug]`, `/login`, `/owner/rooms`, `/staff/reservations`).
- Decisions / blockers:
  - Enforced double-booking immunity in PostgreSQL via partial GiST `ExcludeConstraint` on `(room_id WITH =, daterange(arrival_date, departure_date, '[)') WITH &&) WHERE (status IN ('confirmed', 'checked_in'))`.
  - Scoped idempotency via `(hotel_id, idempotency_key)` + SHA-256 `request_hash` to replay matching retries (`200`) and reject payload reuse (`409`).
- Concepts learned: Race conditions, `READ COMMITTED` TOCTOU gaps, PostgreSQL `btree_gist` exclusion constraints, half-open intervals `[)`, idempotency keys, immutable price snapshots.
- Next task: T05 — Check-in and QR guest sessions (completed below).

### T05 — Check-in and QR guest sessions
- Task ID: T05
- Status: done
- Files changed:
  - `.env.example`, `backend/requirements.txt` (added `qrcode==8.2`), `backend/app/core/config.py`, `backend/app/main.py`
  - `backend/alembic/env.py`, `backend/alembic/versions/0004_add_stays_and_guest_sessions.py`
  - `backend/app/modules/reservations/schemas.py`, `backend/app/modules/reservations/service.py` (added `stay_id` to `ReservationOut`)
  - `backend/app/modules/stays/__init__.py`, `backend/app/modules/stays/models.py`, `backend/app/modules/stays/schemas.py`, `backend/app/modules/stays/service.py`, `backend/app/modules/stays/dependencies.py`, `backend/app/modules/stays/router.py`
  - `backend/tests/test_db_t02.py`, `backend/tests/test_auth_t03.py`, `backend/tests/test_reservations_t04.py`, `backend/tests/test_stays_t05.py`
  - `frontend/lib/api.ts`, `frontend/app/page.tsx`, `frontend/app/staff/reservations/page.tsx`, `frontend/app/guest/access/page.tsx`, `frontend/app/guest/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `15 passed, 1 warning in 190.98s` (T05 test verified static room QR privacy, public access-info scope, check-in role/ready-room/date-window policies, double check-in 409, SHA-256 hashed exchange code & session token storage, single-use credential exchange + room mismatch rejection, cookie + bearer `/guest/me`, and expired/revoked/checked-out 401 rejection; plus all T01–T04 tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0003 -> 0004, add stays and guest_sessions` on dev `DATABASE_URL`.
  - `cd frontend; npm run typecheck && npm run build`: exited `0` (routes `/`, `/_not-found`, `/booking/[slug]`, `/guest`, `/guest/access`, `/login`, `/owner/rooms`, `/staff/reservations`).
- Decisions / blockers:
  - Room QR embeds only static `/guest/access?hotel=<slug>&room=<number>` with zero secrets; reception issues a separate single-use credential that exchanges into an opaque session token (`HttpOnly` cookie + Bearer) stored only as SHA-256 hash.
- Concepts learned: Two-phase credential exchange, hashed opaque tokens vs raw DB storage, static QR vs bearer credential separation, session expiry/revocation enforcement.
- Next task: T06 — Room service (completed below).

### T06 — Room service
- Task ID: T06
- Status: done
- Files changed:
  - `backend/app/core/connections.py` (`connect_timeout=15` for remote cloud DB handshakes)
  - `backend/app/db/models.py`, `backend/app/db/seed.py` (added `seed_menu_and_inventory`), `backend/app/main.py`
  - `backend/alembic/env.py`, `backend/alembic/versions/0005_add_menu_orders_inventory.py`
  - `backend/app/modules/orders/__init__.py`, `backend/app/modules/orders/models.py`, `backend/app/modules/orders/schemas.py`, `backend/app/modules/orders/service.py`, `backend/app/modules/orders/router.py`
  - `backend/tests/conftest.py`, `backend/tests/test_db_t02.py`, `backend/tests/test_auth_t03.py`, `backend/tests/test_reservations_t04.py`, `backend/tests/test_stays_t05.py`, `backend/tests/test_orders_t06.py`
  - `frontend/app/page.tsx`, `frontend/app/guest/page.tsx`, `frontend/app/staff/kitchen/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0004 -> 0005, add menu orders inventory` on dev `DATABASE_URL`.
  - `backend\.venv\Scripts\python.exe -m app.db.seed` (twice on dev `DATABASE_URL`): first run created `{'inventory_created': 3, 'menu_items_created': 3, 'recipes_created': 3}`; second run returned `0/0/0`.
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `17 passed, 1 warning in 240.72s` (invalid qty 422, unavailable item 409, cross-tenant item 404, server-side pricing + immutable snapshot, insufficient stock rollback, idempotent retry + payload mismatch 409, kitchen state machine + 409 invalid transitions, pre-prep cancellation restoring stock once via unique movement constraint, and concurrent 2-connection `SELECT ... FOR UPDATE` stock locking; plus all T01–T05 tests).
  - `cd frontend; npm run typecheck && npm run build`: exited `0` (9 routes including `/guest` and `/staff/kitchen`).
- Decisions / blockers:
  - Locked `inventory_items` rows with `ORDER BY id ASC FOR UPDATE` to prevent deadlocks and negative stock under concurrent orders.
  - Added `backend/app/db/models.py` so standalone scripts (`seed.py`) always load all FK targets in `Base.metadata`.
- Concepts learned: Pessimistic row locking (`SELECT ... FOR UPDATE`), deterministic lock ordering to avoid deadlocks, immutable price snapshots, movement-ledger idempotency (`uq_inv_movements_source_item_reason`), order state machines.
- Next task: T07 — Housekeeping and maintenance (completed below).

### T07 — Housekeeping and maintenance
- Task ID: T07
- Status: done
- Files changed:
  - `backend/app/core/connections.py` (`pool_recycle=120` + libpq TCP keepalives for cloud pooler stability)
  - `backend/app/db/models.py`, `backend/app/main.py`
  - `backend/app/modules/auth/models.py` (`uq_memberships_id_hotel`)
  - `backend/alembic/versions/0006_add_service_requests_and_staff_tasks.py`
  - `backend/app/modules/operations/__init__.py`, `backend/app/modules/operations/models.py`, `backend/app/modules/operations/schemas.py`, `backend/app/modules/operations/service.py`, `backend/app/modules/operations/router.py`
  - `backend/tests/conftest.py`, `backend/tests/test_db_t02.py`, `backend/tests/test_operations_t07.py`
  - `frontend/app/page.tsx`, `frontend/app/guest/page.tsx`, `frontend/app/staff/tasks/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `18 passed, 1 warning in 344.12s` (T07 verified category-to-department routing, unassigned `pending` fallback when no staff exist, deterministic least-open-tasks tie-break scheduling, inactive staff exclusion, role/department isolation & cross-tenant 404, invalid state jumps 409, and cleaning completion marking room `ready` only when no blocking maintenance task is open; plus all T01–T06 tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0005 -> 0006, add service requests and staff tasks` on dev `DATABASE_URL`.
  - `cd frontend; npm run typecheck && npm run build`: exited `0` (10 routes including `/guest` and `/staff/tasks`).
- Decisions / blockers:
  - Fixed Alembic autogenerate constraint order in `0006` so `uq_memberships_id_hotel` is created before `staff_tasks` FK references it (and dropped after `staff_tasks` in `downgrade`).
  - Added libpq TCP keepalives + `pool_recycle=120` to prevent transient Supabase Session Pooler connection drops during long sessions.
- Concepts learned: Service boundaries, deterministic scheduling (least-open-tasks + tie-break), cross-department RBAC, conditional state side-effects (cleaning completion vs blocking maintenance).
- Next task: T08 — Real-time synchronization (completed below).

### T08 — Real-time synchronization
- Task ID: T08
- Status: done
- Files changed:
  - `.env.example`, `README.md`, `backend/app/core/config.py`, `backend/app/db/models.py`, `backend/app/main.py`
  - `backend/alembic/versions/0007_add_outbox_events.py`
  - `backend/app/modules/realtime/__init__.py`, `backend/app/modules/realtime/models.py`, `backend/app/modules/realtime/outbox.py`, `backend/app/modules/realtime/publisher.py`, `backend/app/modules/realtime/router.py`
  - `backend/app/modules/reservations/service.py`, `backend/app/modules/stays/service.py`, `backend/app/modules/orders/service.py`, `backend/app/modules/operations/service.py`
  - `backend/tests/conftest.py`, `backend/tests/test_db_t02.py`, `backend/tests/test_realtime_t08.py`
  - `frontend/lib/useRealtimeSync.ts`, `frontend/app/guest/page.tsx`, `frontend/app/staff/kitchen/page.tsx`, `frontend/app/staff/tasks/page.tsx`, `frontend/app/staff/reservations/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `19 passed, 1 warning in 352.64s` (T08 verified transactional outbox atomicity on commit/rollback, zero-PII `{event_id, type, entity_id, version, occurred_at}` payloads, worker publishing via `FOR UPDATE SKIP LOCKED` + simulated Redis failure backoff, authenticated WebSocket staff & guest endpoints, cross-tenant `4404` & unauthenticated `4401` rejections, two-session live updates without refresh, and reconnect snapshot refetch; plus all T01–T07 tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0006 -> 0007, add outbox events` on dev `DATABASE_URL`.
  - `cd frontend; npm run typecheck && npm run build`: exited `0` (all 10 routes).
- Decisions / blockers:
  - Fixed `session.flush()` placement in `reservations/service.py` and `orders/service.py` inside `try ... except IntegrityError` so concurrent `ExclusionViolation` / unique constraint conflicts always return `409`.
  - Verified short-lived DB check in WebSocket handlers so SQLAlchemy connections are released before opening long-lived `redis.asyncio` Pub/Sub streams.
- Concepts learned: Transactional outbox pattern, Redis Pub/Sub (`redis.asyncio`), async WebSockets, exponential backoff reconnection + snapshot refetch, eventual consistency.
- Next task: T09 — Automation worker (completed below).

### T09 — Automation worker
- Task ID: T09
- Status: done
- Files changed:
  - `README.md`, `backend/requirements.txt` (added `celery==5.7.0`, `kombu==5.7.0`, `billiard==4.3.2`, `amqp==5.4.2`, `vine==5.1.0`, `click-didyoumean`, `click-plugins`, `click-repl`, `prompt_toolkit`, `python-dateutil`, `six`, `tzlocal`, `wcwidth`)
  - `backend/app/db/models.py`, `backend/app/main.py`
  - `backend/alembic/versions/0008_add_notifications_and_failed_at.py`
  - `backend/app/modules/realtime/models.py` (`failed_at`), `backend/app/modules/realtime/publisher.py` (SAVEPOINT + bounded `max_attempts` dead-lettering + `on_event` automation hook)
  - `backend/app/modules/automation/__init__.py`, `backend/app/modules/automation/models.py`, `backend/app/modules/automation/email_adapter.py`, `backend/app/modules/automation/schemas.py`, `backend/app/modules/automation/service.py`, `backend/app/modules/automation/router.py`
  - `backend/app/workflows/__init__.py`, `backend/app/workflows/celery_app.py`, `backend/app/workflows/tasks.py`
  - `backend/tests/conftest.py`, `backend/tests/test_db_t02.py`, `backend/tests/test_realtime_t08.py`, `backend/tests/test_automation_t09.py`
  - `frontend/app/page.tsx`, `frontend/app/owner/automation/page.tsx`
- Commands and actual test results:
  - `backend\.venv\Scripts\python.exe -m pytest -v`: `22 passed, 1 warning in 271.04s` (T09 verified Celery task & Beat schedule registration, Upstash `rediss://` TLS broker config, duplicate-event notification dedupe via unique `dedupe_key`, retry with backoff after simulated email failure, bounded dead-letter `failed_at` visibility + RBAC `403`/`404`, and controlled-clock scheduled jobs for overdue task escalation, daily low-stock alerts, and hotel-local arrival reminders; plus all T01–T08 tests).
  - `backend\.venv\Scripts\alembic.exe upgrade head`: applied `0007 -> 0008, add notifications and failed_at` on dev `DATABASE_URL`.
  - `cd frontend; npm run typecheck && npm run build`: exited `0` (all 11 routes including `/owner/automation`).
- Decisions / blockers:
  - Configured Celery `broker_use_ssl` and `redis_backend_use_ssl` with `ssl.CERT_REQUIRED` for Upstash `rediss://` TLS compatibility; verified live broker connection.
  - Wrapped each outbox event processing in a SQLAlchemy `SAVEPOINT` (`begin_nested()`) so failed automation hooks roll back cleanly while recording `attempts`, `next_attempt_at`, and `failed_at` after `max_attempts`.
- Concepts learned: At-least-once delivery, idempotency via unique `dedupe_key` (`ON CONFLICT DO NOTHING`), exponential backoff + dead-lettering, Celery worker/beat scheduling, controlled-clock testing.

## Session log — T10 (Billing and checkout)
- Added `razorpay_webhook_secret` configuration in `backend/app/core/config.py` and `.env.example`.
- Added billing ORM models (`Invoice`, `InvoiceLine`, `Payment`) in `backend/app/modules/billing/models.py`, registered in `backend/app/db/models.py`, and created Alembic migration `0009_add_invoices_and_payments` (applied cleanly to both dev and test Supabase databases).
- Implemented billing service, schemas, and router in `backend/app/modules/billing/` and wired into `backend/app/main.py`:
  - `GET /api/v1/guest/invoice` and `GET /api/v1/hotels/{id}/stays/{id}/invoice` (deterministic stay-night + `delivered` room-service line aggregation via `UNIQUE (invoice_id, source_type, source_id)` with zero double-counting).
  - `POST /api/v1/hotels/{id}/stays/{id}/finalize-invoice` (`draft` -> `finalized` immutable snapshot).
  - `POST /api/v1/hotels/{id}/invoices/{id}/record-payment` (manual demo capture with duplicate `provider_reference` protection and exact-balance validation).
  - `POST /api/v1/hotels/{id}/stays/{id}/check-out` (blocks unpaid check-out with `409` unless `owner` provides `settlement_override=true` + `override_reason`; atomically revokes active `guest_sessions`, marks non-`out_of_service` room `dirty`, creates housekeeping cleaning `StaffTask`, and emits `reservation.checked_out` & `task.created` outbox events).
  - `POST /api/v1/hotels/{id}/invoices/{id}/razorpay-order` & `POST /api/v1/webhooks/razorpay` (HMAC-SHA256 signature verification, `provider_event_id` dedupe, amount/currency validation, and `flush()` before captured-sum transition to `paid`).
- Added Stay Invoice panel in `frontend/app/guest/page.tsx`, Billing & Checkout link on `checked_in` stays in `frontend/app/staff/reservations/page.tsx`, and staff billing/payment/checkout page in `frontend/app/staff/billing/[stayId]/page.tsx`.
- Added `backend/tests/test_billing_t10.py` (`test_billing_totals_duplicate_payments_unpaid_checkout_and_session_revocation`, `test_razorpay_test_order_and_signed_webhook_verification_and_dedupe`) and updated table reset lists in `backend/tests/conftest.py` and `backend/tests/test_db_t02.py`.
- Verified end-to-end: `backend pytest -v` (`24 passed, 1 warning in 469.77s`), `alembic upgrade head` (`0008 -> 0009`), `frontend npm run typecheck` (`tsc --noEmit`), and `frontend npm run build` (`next build`).
- Concepts learned: Idempotent line aggregation (`UNIQUE (invoice_id, source_type, source_id)`), invoice state machine immutability (`draft -> finalized -> paid`), owner-only settlement overrides with audit reasons, HMAC-SHA256 webhook verification with `provider_event_id` dedupe, and explicit `session.flush()` under `autoflush=False`.

## Session log — T11 (Inventory, feedback and analytics)
- Added `AuditLog`, `FeedbackToken`, and `Feedback` ORM models in `backend/app/modules/analytics/models.py`, registered in `backend/app/db/models.py`, and created Alembic migration `0010_add_feedback_and_audit_logs` (applied cleanly to both dev and test Supabase databases).
- Implemented owner inventory CRUD, movement tracking, and audit logging in `backend/app/modules/inventory/` (`GET /api/v1/hotels/{id}/inventory`, `POST`, `PATCH`, `POST .../adjust` with `Idempotency-Key` support and negative-stock rejection, `GET .../movements`, `DELETE` guarded against referenced items) and `GET /api/v1/hotels/{id}/audit-logs`.
- Implemented post-checkout scoped expiring feedback links & public submission (`FeedbackToken` SHA-256 hashing + `Feedback` `UNIQUE (stay_id)`): automatic `feedback_token` creation at checkout in `backend/app/modules/billing/service.py` (plus `billing.checkout_override` audit logging), `POST /api/v1/hotels/{id}/stays/{id}/feedback-link`, `GET /api/v1/public/feedback`, `POST /api/v1/public/feedback`, and `GET /api/v1/hotels/{id}/feedback`.
- Implemented SQL-aggregated owner KPI analytics in `backend/app/modules/analytics/service.py` (`GET /api/v1/hotels/{id}/analytics?start_date=&end_date=`): nightly accrued revenue recognition excluding `cancelled` bookings, Occupancy, ADR, RevPAR with `null` on zero denominator, F&B delivered revenue, task response/completion avg seconds (`EXTRACT(EPOCH ...)`), ratings, and low-stock summary.
- Wired `inventory_router` and `analytics_router` in `backend/app/main.py`; added `frontend/app/owner/inventory/page.tsx`, `frontend/app/owner/analytics/page.tsx`, `frontend/app/feedback/page.tsx`, feedback link display on `frontend/app/staff/billing/[stayId]/page.tsx`, and home navigation links in `frontend/app/page.tsx`.
- Added `backend/tests/test_analytics_t11.py` (`test_owner_inventory_crud_adjustments_audit_and_rbac`, `test_post_checkout_feedback_token_lifecycle_and_owner_analytics_kpis`) and updated table reset lists in `backend/tests/conftest.py` and `backend/tests/test_db_t02.py`.
- Verified end-to-end: `backend pytest -v` (`26 passed, 1 warning in 542.36s`), `alembic upgrade head` (`0009 -> 0010`), `frontend npm run typecheck` (`tsc --noEmit`), and `frontend npm run build` (`next build`).
- Concepts learned: SQL window-overlap date math (`GREATEST`/`LEAST`), nightly accrued revenue recognition excluding cancelled bookings, zero-denominator null KPI handling, row-locked inventory adjustments with `InventoryMovement` + `AuditLog`, and scoped single-use post-checkout feedback tokens.

## Session log — T12 (RAG ingestion and retrieval)
- Added `pgvector==0.5.1`, `pypdf==7.3.1`, and `python-multipart==0.0.34` in `backend/requirements.txt` and added configurable `rag_*` settings in `backend/app/core/config.py` and `.env.example` (defaulting `RAG_PROVIDER=fake` so tests require zero external API keys while supporting `openai_compatible`).
- Added `KnowledgeDocument` and `DocumentChunk` ORM models (`Vector(384)`, HNSW `vector_cosine_ops` index, GIN `to_tsvector('english', text)` index, `UNIQUE (hotel_id, title, version)`, `UNIQUE (document_id, chunk_index)`) in `backend/app/rag/models.py`, registered in `backend/app/db/models.py`, and created Alembic migration `0011_add_knowledge_rag` (applied to both dev and test Supabase DBs).
- Implemented safe PDF/UTF-8 text parsing (`backend/app/rag/parser.py`, size limits, magic-byte check, no arbitrary URL fetching), ~400-token / 60-overlap page-preserving chunking (`backend/app/rag/chunker.py`), configurable fake/OpenAI-compatible providers (`backend/app/rag/providers.py`), and hybrid pgvector cosine + PostgreSQL OR full-text search with Reciprocal Rank Fusion (`k=60`), prompt-injection sanitization, live-price/availability abstention guard, document versioning, and hard chunk deletion (`backend/app/rag/service.py`, `backend/app/rag/router.py`, wired into `backend/app/main.py`).
- Added Owner Knowledge UI (`frontend/app/owner/knowledge/page.tsx`), Guest Policy Q&A panel (`frontend/app/guest/page.tsx`), FormData upload header handling in `frontend/lib/api.ts`, and home link in `frontend/app/page.tsx`.
- Added `backend/tests/test_rag_t12.py` (`test_rag_chunking_limits_file_validation_and_versioning`, `test_rag_known_answer_no_answer_deleted_doc_malicious_instruction_and_cross_tenant`) and updated table reset lists in `backend/tests/conftest.py` and `backend/tests/test_db_t02.py`.
- Verified end-to-end: `backend pytest -v` (`28 passed, 1 warning in 536.55s`), `alembic upgrade head` (`0010 -> 0011`), `frontend npm run typecheck` (`tsc --noEmit`), and `frontend npm run build` (`next build`).
- Concepts learned: Token-window chunking with overlap and page provenance, pgvector HNSW cosine search (`<=>`), PostgreSQL OR full-text search vs strict AND `plainto_tsquery`, Reciprocal Rank Fusion (RRF), untrusted-document prompt-injection defense, and abstention guarantees.

## Session log — T13 (Agentic concierge)
- Added `langgraph==1.3.3` (and transitive LangGraph/LangChain Core pins) in `backend/requirements.txt`; added `agent_provider`, `agent_max_tool_calls=8`, and `agent_timeout_seconds=15.0` in `backend/app/core/config.py` and `.env.example`.
- Added `AgentRun` and `AgentAction` ORM models (`UNIQUE (hotel_id, action_id)`, nullable `stay_id`, redacted traces, token counts, latency) in `backend/app/agents/models.py`, registered in `backend/app/db/models.py`, and created Alembic migration `0012_add_agent_runs_and_actions` (plus `transaction_per_migration=True` in `backend/alembic/env.py` and `pool_recycle=45` in `backend/app/core/connections.py` for cloud pooler stability).
- Built strict Pydantic tool schemas (`ConfigDict(extra="forbid")`, no model-controlled tenant ID or arbitrary SQL) and domain-service-backed tool executors (`search_policy`, `get_menu`, `get_order_status`, `create_service_request`, `prepare_food_order`, `confirm_food_order`, `check_availability`, `prepare_reservation`, `confirm_reservation`) in `backend/app/agents/schemas.py` and `backend/app/agents/tools.py` with server-enforced permission scopes (`guest` vs `public_booking`), PII redaction, and persistent `action_id` idempotency.
- Implemented a LangGraph `StateGraph` supervisor + specialist nodes (`knowledge`, `operations`, `room_service`, `booking`, `respond`) in `backend/app/agents/graph.py` with configurable fake/OpenAI-compatible planner (`backend/app/agents/llm_adapter.py`), explicit confirmation binding (`prepare_* -> confirm_*`), clarifying questions, 8-tool step budget, timeout enforcement, and truthful partial success reporting.
- Wired `POST /api/v1/guest/assistant/messages`, `POST /api/v1/public/{slug}/assistant/messages`, and `GET /api/v1/hotels/{hotel_id}/agent-runs` in `backend/app/agents/router.py` & `backend/app/main.py`; added AI Concierge chat & confirmation cards in `frontend/app/guest/page.tsx`, Public Booking Assistant in `frontend/app/booking/[slug]/page.tsx`, and redacted Agent Trace history in `frontend/app/owner/analytics/page.tsx`.
- Added `backend/tests/test_agents_t13.py` (`test_guest_concierge_multi_intent_partial_success_idempotency_and_confirmation`, `test_agent_security_invalid_args_injection_unauthorized_budget_timeout_and_public_booking`) and updated `backend/tests/conftest.py` and `backend/tests/test_db_t02.py`.
- Verified end-to-end: `backend pytest -v` (`30 passed in 325.70s`), `alembic upgrade head` (`0011 -> 0012`), `frontend npm run typecheck` (`tsc --noEmit`), and `frontend npm run build` (`next build`, 15 routes).
- Concepts learned: LangGraph `StateGraph` supervisor routing, server-side tool authorization boundaries, strict `extra="forbid"` tool schemas, confirmation-bound payload hashing, persistent action idempotency, step-budget/timeout caps, and per-migration transactions for remote DDL reliability.

## Session log — T14 (Evaluation)
- Added `retrieval_mode` (`hybrid_rrf`, `keyword_only`, `vector_only`) and `retrieve_knowledge_chunks` in `backend/app/rag/service.py`, tightened `_LIVE_PRICE_AVAILABILITY_RE` (caught live seasonal price miss `dev_09`), and expanded citation snippets to 1200 chars (`WIFI-COURTYARD` grounding); also fixed 4 intent/routing gaps surfaced by evaluation in `backend/app/agents/llm_adapter.py`.
- Created 56 synthetic labeled evaluation scenarios split cleanly into `evaluations/datasets/dev.json` (`30` dev) and `evaluations/datasets/heldout.json` (`26` held-out) plus synthetic corpus `evaluations/datasets/corpus.json`, covering retrieval, answerability, tool selection, arguments, multi-intent, permissions, and failures.
- Implemented `evaluations/runner/metrics.py` and `evaluations/runner/run_eval.py` (deterministic CI-safe evaluation by default; `--paid` opt-in guarded against accidental live API billing), measuring Recall@5, answerability accuracy, deterministic groundedness, tool accuracy, exact argument accuracy, verified DB task completion, unauthorized action rejection, latency (mean & p95), and token counts across RAG (`keyword_only` vs `vector_only` vs `hybrid_rrf`) and Agent (`single_agent_baseline` vs `langgraph_routed`) ablations.
- Generated actual unedited evaluation reports in `evaluations/reports/latest_report.json` and `docs/evaluation_report.md` (`hybrid_rrf` Recall@5 `1.0`, Answerability `1.0`, Groundedness `0.9706` vs `vector_only` Answerability `0.9412`; `langgraph_routed` Tool Acc `1.0`, Arg Acc `1.0`, DB Completion `1.0`, Unauth Rejection `1.0` vs `single_agent_baseline` Tool Acc `0.7692`, DB Completion `0.8387`).
- Exposed `GET /api/v1/hotels/{hotel_id}/evaluation-report` in `backend/app/modules/analytics/router.py` and added the Regression Evaluation Report panel in `frontend/app/owner/analytics/page.tsx`.
- Added `backend/tests/test_eval_t14.py` (`test_eval_dataset_separation_and_paid_opt_in_guard`, `test_deterministic_evaluation_runner_generates_real_report`).
- Verified end-to-end: `backend pytest -v` (`32 passed in 603.78s (0:10:03)`), `frontend npm run typecheck` (`tsc --noEmit`), and `frontend npm run build` (`next build`, 15 routes).
- Concepts learned: Dev vs. held-out regression evaluation, retrieval & routing ablation design, calibrated deterministic groundedness vs. unanswerable abstention scoring, verified DB outcome checks, and fixing real planner/guardrail regressions surfaced by evaluation.
- Next task: T15 — Hardening.

## T15 — Hardening
- Date: 2026-12-13
- Files changed: `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `backend/app/core/config.py`, `backend/app/core/logging.py`, `backend/app/core/security.py`, `backend/app/main.py`, `backend/app/modules/stays/router.py`, `backend/app/modules/stays/schemas.py`, `backend/scripts/secret_scan.py`, `backend/scripts/backup_restore_drill.py`, `backend/scripts/load_test.py`, `backend/tests/test_hardening_t15.py`, `frontend/package.json`, `frontend/playwright.config.ts`, `frontend/lib/api.ts`, `frontend/tests/core-journey.spec.ts`.
- Verification:
  - `secret_scan.py`: passed (`0` exposed secrets across tracked files).
  - Full backend suite: `pytest -v` passed `34/34` (`test_hardening_t15.py` `2/2` plus all T01–T14 suites).
  - Backup/restore drill (`backup_restore_drill.py`): `tables_verified=9`, `rows_restored=8`, `backup_bytes=2714`, `checksum_match=true`, `counts_match=true`, `duration_ms=11057.02`.
  - Concurrency load test (`load_test.py`, `concurrency=8`): `total_requests=30`, `duration_s=13.895`, `throughput_rps=2.16`, `p50_ms=2663.62`, `p95_ms=5321.32`, `p99_ms=5321.66`, `server_5xx_errors=0`, `availability_200_count=8`, `overlapping_booking_winners=1`, `stock_limited_orders_placed=3`, `remaining_stock=0.0`, `concierge_200_count=6`.
  - Frontend verification: `npm run typecheck`, `npm run build` (`15/15` static/dynamic routes), and Playwright `core-journey.spec.ts` (`1/1` passed in `3.3s`).
- Concepts learned: Sliding-window rate limiting (`429` + `Retry-After`), double-submit cookie + Origin CSRF defense on cookie-authenticated mutations, strict CORS allowlists, structured PII-redacted JSON logging with request IDs, generic auth-provider error normalization, secret scanning, verified backup/restore checksum drills, and concurrency load testing.
- Next task: T16 — Deployment and demo.

## T16 — Deployment and demo
- Date: 2026-12-13
- Files changed: `README.md`, `backend/Dockerfile`, `render.yaml`, `backend/app/db/seed.py`, `backend/scripts/demo_reset.py`, `backend/tests/test_deploy_t16.py`, `docs/architecture_and_demo.md`.
- Verification:
  - Cloud release migration & seed (`alembic upgrade head`, `python -m app.db.seed` twice, `scripts/verify_cloud_infra.py`): passed against live Supabase PostgreSQL 17.12 (`btree_gist` + `vector`) and Upstash Redis TLS; idempotent second seed returned `0` created across all groups (`roles=5`, `documents=2`, `reservations=3` added on first pass alongside existing 12 rooms, menu, and inventory).
  - `secret_scan.py`: passed (`0` exposed secrets across tracked files).
  - Backend verification: `tests/test_auth_t03.py tests/test_eval_t14.py tests/test_deploy_t16.py` passed `6/6` (`246.25s`); preceding `pytest -v` passed `33/35` (`test_auth_t03` & `test_eval_t14` hit Supabase TCP disconnects during host sleep idle gap, then passed cleanly in the targeted re-run).
  - Frontend verification: `npm run typecheck`, `npm run build` (`15/15` routes), and Playwright `core-journey.spec.ts` (`1/1` passed in `2.0s`).
- Concepts learned: Release-step DB migrations (`preDeployCommand`), worker/beat topology parity, fail-fast production guards on destructive demo resets, deterministic PDF fixture ingestion for live demos, and pilot legal/tax/privacy gating.
- Blockers / user release steps: No PaaS CLI tokens (Render/Vercel) in session environment; connect GitHub `main` to Vercel (frontend) and Render (`render.yaml` Blueprint) with secret env vars configured in platform dashboards for external hosted URLs.

### CI Hotfix — Cookie Expiration UTC Normalization
- Date: 2026-12-14
- Root cause: PostgreSQL containers configured with `Etc/UTC` return `ZoneInfo('Etc/UTC')` via `psycopg`, which failed Starlette's `set_cookie(..., usegmt=True)` check (`email.utils.format_datetime` requires exact `datetime.timezone.utc`).
- Files changed: `backend/app/modules/stays/router.py`, `backend/app/modules/stays/service.py`, `backend/tests/test_stays_t05.py`.
- Verification: `secret_scan.py` passed (`0` secrets); full `pytest -v` passed **`37/37`** (`1110.29s`, including `SET TIME ZONE 'Etc/UTC'` and `ZoneInfo` cookie regression tests); frontend `typecheck`, `next build`, and Playwright `core-journey.spec.ts` passed (`1/1` in `7.7s`).

### Groq Cloud Free-Tier LLM + CPU `all-MiniLM-L6-v2` Integration
- Date: 2026-12-14
- Scope: Integrated Groq Cloud OpenAI-compatible inference (`https://api.groq.com/openai/v1`, `LLM_API`, primary `openai/gpt-oss-120b`, alternative `openai/gpt-oss-20b`), local CPU `sentence-transformers/all-MiniLM-L6-v2` 384-dim embeddings (independent of Groq), embedding-version vector filtering, and free-tier rate/token/retry protection without paid fallback.
- Files changed: `.env.example`, `backend/requirements-embeddings.txt`, `backend/app/core/config.py`, `backend/app/core/llm_client.py`, `backend/app/core/logging.py`, `backend/app/agents/llm_adapter.py`, `backend/app/agents/tools.py`, `backend/app/rag/providers.py`, `backend/app/rag/service.py`, `backend/app/db/seed.py`, `backend/scripts/secret_scan.py`, `backend/scripts/live_groq_smoke.py`, `backend/tests/test_groq_integration.py`, `evaluations/runner/run_eval.py`, `docs/live_groq_evaluation_report.md`, `evaluations/reports/live_groq_heldout_report.json`, `README.md`.
- Verification:
  - `GET /models` & structured JSON check: `openai/gpt-oss-120b` & `openai/gpt-oss-20b` verified (`reasoning_effort="low"`, Groq free limit `8,000` TPM / `1,000` RPD).
  - Non-destructive re-embed: seeded demo policy PDFs on both `DATABASE_URL` and `TEST_DATABASE_URL` created `v2` (`sentence-transformers/all-MiniLM-L6-v2-384`), keeping `v1` as `superseded`.
  - MiniLM CPU memory (`WorkingSet64` / `PeakWorkingSet64`): rose from `13–58 MB` to `~498–500 MB` (`~644 MB` peak), indicating >=`1 GB` RAM host recommended when local CPU embeddings are enabled.
  - Live 6-scenario smoke test (`scripts/live_groq_smoke.py`): `6/6` passed with verified PostgreSQL rows (`7` Groq reqs, `4,002` tokens, `0` `429` errors).
  - Live sequential held-out eval (`run_eval.py --split heldout --paid`): `1.0` Recall@5, `1.0` Answerability, `0.75` Groundedness; `langgraph_routed` vs `single_agent_baseline` Tool Acc `0.6667` vs `0.5556`, Exact Arg Acc `0.375` vs `0.3125`, Verified DB Completion `0.6` vs `0.4667`, `0.3333` Unauth Rejection (`57` requests, `34,111` total tokens, `0` `429`s, `$0.0`).
  - Targeted regression tests (`tests/test_groq_integration.py`, `test_eval_t14.py`, `test_agents_t13.py`, `test_rag_t12.py`): **`10 passed in 514.80s`**.

### Free Portfolio Deployment Prep (Vercel Hobby + Render Free + Supabase + Upstash + Groq)
- Date: 2026-12-14
- Scope: Configured Render Free Web Service (`render.yaml`, `$PORT`, `OUTBOX_INLINE_PUBLISH=true`, `RAG_EMBEDDING_PROVIDER=fake` within `512 MB` RAM limit) while preserving multi-service worker topology in `render.production.yaml`; added automatic cross-site `SameSite=None; Secure` + frontend `csrf_token` session storage for Vercel <-> Render requests; created `docs/deployment.md`.
- Files changed: `.env.example`, `render.yaml`, `render.production.yaml`, `backend/Dockerfile`, `backend/app/core/config.py`, `backend/app/modules/stays/router.py`, `frontend/lib/api.ts`, `frontend/app/guest/access/page.tsx`, `backend/tests/test_free_deployment.py`, `docs/deployment.md`.
- Verification:
  - `secret_scan.py`: `0` findings across tracked files.
  - Backend deployment/security suite (`tests/test_free_deployment.py`, `test_stays_t05.py`, `test_hardening_t15.py`, `test_deploy_t16.py`, `test_health.py`): **`15 passed in 105.75s`**.
  - Frontend (`NEXT_PUBLIC_API_BASE_URL=https://stayos-api.onrender.com`): `npm run typecheck`, `npm run build` (`15/15` routes), and Playwright `core-journey.spec.ts` (`1/1` passed in `2.6s`).


### QStash Hosted Automation & FastEmbed Free-Tier Integration
- Date: 2026-12-15
- Scope: Integrated Upstash QStash (`AUTOMATION_SCHEDULER=qstash`) as the free hosted alternative to Celery Worker/Beat with signed `Upstash-Signature` HS256 JWT + SHA-256 body verification (`/api/v1/internal/qstash/{job_name}`), key-rotation support (`QSTASH_CURRENT_SIGNING_KEY` / `QSTASH_NEXT_SIGNING_KEY`), and strict mutual exclusion against Celery (`409` on QStash when `celery`, empty `beat_schedule` and `RuntimeError` on Celery tasks when `qstash`); added `backend/scripts/qstash_schedules.py` (`4` cron schedules, `149` msgs/day). Integrated `fastembed==0.10.0` ONNX `sentence-transformers/all-MiniLM-L6-v2` (384-dim, versioned `fastembed/all-MiniLM-L6-v2-384`), reducing CPU embedding RSS to `204.9 MB` (`237.4 MB` peak) within Render Free's `512 MB` RAM limit, and updated `render.yaml`, `.env.example`, `README.md`, and `docs/deployment.md`.
- Files changed: `backend/requirements.txt`, `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/rag/providers.py`, `backend/app/modules/automation/qstash.py`, `backend/app/modules/automation/router.py`, `backend/app/workflows/celery_app.py`, `backend/app/workflows/tasks.py`, `backend/scripts/qstash_schedules.py`, `backend/scripts/live_groq_smoke.py`, `backend/tests/test_qstash_fastembed.py`, `backend/tests/test_free_deployment.py`, `backend/tests/test_groq_integration.py`, `render.yaml`, `.env.example`, `docs/deployment.md`, `README.md`, `PROGRESS.md`.
- Verification:
  - FastEmbed RSS measurement (`fastembed==0.10.0`, `all-MiniLM-L6-v2`): `WorkingSet64=204.9 MB`, `PeakWorkingSet64=237.4 MB` (vs `498–500 MB` / `643.8 MB` peak for PyTorch `sentence-transformers`).
  - Live Groq connectivity check (`openai/gpt-oss-120b` via `LLM_API`): passed (`139` tokens).
  - Live 6-scenario Groq + FastEmbed smoke (`scripts/live_groq_smoke.py`): `6/6` passed (`7` requests, `4,019` tokens, `0` `429` errors).
  - `secret_scan.py`: `0` exposed secrets across tracked files.
  - Targeted backend regression suite (`test_qstash_fastembed.py`, `test_free_deployment.py`, `test_automation_t09.py`, `test_groq_integration.py`, `test_stays_t05.py`, `test_hardening_t15.py`, `test_health.py`): **`23 passed in 183.89s`**.
  - Frontend (`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000` + demo Supabase env): `npm run typecheck`, `npm run build` (`15/15` routes), and Playwright `core-journey.spec.ts` (`1/1` passed in `6.6s`).

### Redesign Phase 1 — Foundations (Connectivity, Roles, Design System & Shared Auth Shell)
- Date: 2026-12-15
- Branch: `feat/role-based-ux-redesign` (kept off `main` pending remaining phases)
- Scope:
  - Diagnosed deployed `"Failed to fetch"` at `https://stay-os-eight.vercel.app/`: confirmed Vercel build targets `https://stayos-api-p5sf.onrender.com`, Render `/health` (`200`), `/health/ready` (`200`, Postgres + `btree_gist`/`vector` + Redis OK), and demo availability (`200`, `The Banyan Courtyard (Demo)` seeded), while `OPTIONS` preflight with `Origin: https://stay-os-eight.vercel.app` fails (`400 Disallowed CORS origin`) because Render's `CORS_ORIGINS` / `FRONTEND_BASE_URL` need `https://stay-os-eight.vercel.app`. Updated `config.py` so configured `FRONTEND_BASE_URL` is automatically included in `effective_cors_origins`, and added friendly network error translation in `frontend/lib/api.ts`.
  - Audited backend roles and introduced scoped `"manager"` role (`STAFF_ROLES` + Alembic `0013_add_manager_role.py`): authorized for operational rooms/readiness, reservations, check-in/out (no unpaid settlement override), billing, guest credentials/QR, staff task assignment/transitions, kitchen orders, notifications, feedback, and read-only inventory; denied (`403`) on financial `/analytics`, `/audit-logs`, `/evaluation-report`, room creation/renaming, inventory mutations, `/knowledge/*`, `/agent-runs`, and `/automation/failed-events`.
  - Established shared hospitality SaaS design system (`#102C29` forest green, `#F7F7F2` ivory, `#FFFFFF` surfaces, `#B69A65` muted gold, `#172B29` ink) in `globals.css` and reusable primitives/SVG icons (`frontend/components/ui/*`).
  - Implemented `AuthProvider`, `/api/v1/me` membership resolution, server-verified role landing routing (`owner -> /owner/analytics`, `manager -> /manager`, `reception -> /staff/reservations`, `kitchen -> /staff/kitchen`, `housekeeping/maintenance -> /staff/tasks`), expired session redirect (`/login?expired=1`), logout cleanup, `/manager` hub, redesigned `/login`, and wrapped all 9 restricted `/owner/*` & `/staff/*` routes in `AuthenticatedShell` (collapsible sidebar, role-filtered nav, breadcrumbs, real notification count, profile menu, mobile drawer, and route restriction screen).
- Verification:
  - `secret_scan.py`: `0` exposed secrets across tracked files.
  - Backend: `test_manager_role.py` (`2/2`), `test_deploy_t16.py` (`1/1`), `test_free_deployment.py` (`3/3`), `test_health.py` (`6/6`) passed in the combined run (`task-2847`), and `test_hardening_t15.py` passed (`2/2` in `78.62s` on re-run after a transient exclusion-constraint deadlock).
  - Frontend: `npm run typecheck`, `npm run build` (`16/16` routes), and Playwright `npx playwright test` (`4 passed in 21.3s` across `core-journey.spec.ts` and `auth-and-roles.spec.ts`).

### Redesign Phase 2 — Customer Experience & PostgreSQL Deadlock Fix
- Date: 2026-12-15
- Scope:
  - **PostgreSQL Deadlock Root-Cause Fix:** Added row-level locking (`.with_for_update(of=Room)`) when selecting the target room inside `create_public_reservation` (`backend/app/modules/reservations/service.py`), serializing concurrent booking attempts for the same room cleanly before overlap checks and `INSERT` so concurrent GiST exclusion constraint (`ex_reservations_no_overlap`) checks never deadlock (`test_reservations_t04.py` + `test_hardening_t15.py`: `4 passed in 142.34s`).
  - **Public Landing Page (`/`):** Rebuilt `frontend/app/page.tsx` with hospitality branding, `"Intelligent hospitality. Automated operations."` hero, `"Book a Stay"` and `"Staff & Owner Sign In"` CTAs, capability overview, workflow preview, and footer; removed all raw internal operational module links from `/`.
  - **Public Booking (`/booking/[slug]`):** Displays resolved hotel name (`availability.hotel_name`), auto-loads initial availability, adds room amenity summaries, capacity badges, sticky booking summary, confirmation card, retryable `ErrorBanner`, and conversational booking assistant.
  - **Guest Portal & AI Concierge (`/guest/access`, `/guest`):** Redesigned mobile-first guest experience with sticky room welcome bar, quick service cards, mobile bottom navigation bar, Dining/Requests/Orders/Invoice cards, and a hospitality AI Concierge chat with suggested prompts, grounded citations, human-friendly action status pills, and explicit confirmation cards for paid actions.
- Verification:
  - `npm run typecheck`, `npm run build` (`16/16` routes), and Playwright (`core-journey.spec.ts` + `auth-and-roles.spec.ts`): **`4 passed in 39.1s`**.

### Redesign Phase 3 — Owner Experience
- Date: 2026-12-15
- Scope:
  - **Executive Overview (`/owner/analytics`):** Replaced CRUD-heavy layout with insights-first KPI cards (Recognized Revenue, Occupancy Rate, ADR & RevPAR, Guest Satisfaction & Task SLA), date-range quick presets (`7/14/30 Days`) + custom filter, real backend Revenue Mix & Capacity/Execution progress visualizations, Low-Stock Operational Alerts, Recent Guest Feedback, and collapsible AI Governance/Evaluation traces.
  - **Owner Operational Views (`/owner/rooms`, `/owner/inventory`, `/owner/automation`, `/owner/knowledge`):** Rebuilt with consistent hospitality design tokens, readiness/low-stock/channel filters, inventory search, document version badges, `Skeleton` loaders, `EmptyState`, and retryable `ErrorBanner`s (`manager` granted room readiness controls and read-only inventory/alerts).
- Verification:
  - `npm run typecheck`, `npm run build` (`16/16` routes), and Playwright (`4 passed in 26.0s`).

### Redesign Phase 4 — Manager & Staff Experience
- Date: 2026-12-15
- Scope:
  - **Manager Operations Hub (`/manager`):** Built live shift hub pulling authorized `/reservations`, `/rooms`, `/tasks`, `/inventory`, and `/notifications` over WebSockets: displays due arrivals/departures, room readiness counts, open & overdue department workload, low-stock alerts, one-click task auto-assignment, and direct department queue links.
  - **Reception (`/staff/reservations` & `/staff/billing/[stayId]`):** Added shift summary strip, status filter tabs, guest/ref/room search, guest key & room QR presentation cards, itemized folio layout, payment ledger, and owner-only `settlement_override` visibility.
  - **Culinary (`/staff/kitchen`) & Housekeeping/Maintenance (`/staff/tasks`):** Added queue counters, status filters, live search, overdue SLA badges, role-tailored department titles (`Housekeeping Queue`, `Maintenance Queue`), room-readiness quick links, and one-tap task/order transitions.
- Verification:
  - `npm run typecheck`, `npm run build` (`16/16` routes), and Playwright (`7 passed in 16.9s` together with Phase 5 responsive/role assertions).

### Redesign Phase 5 — Final Verification
- Date: 2026-12-16
- Branch: `feat/role-based-ux-redesign` (kept off `main` until final user merge/release)
- Scope:
  - Added multi-viewport responsive, accessibility, and role-restriction Playwright specs (`frontend/tests/roles-and-responsive.spec.ts`) across desktop (`1280x800`), tablet (`768x1024`), and mobile (`390x844`), and captured screenshots under `docs/screenshots/` (`owner-overview-desktop.png`, `manager-hub-tablet.png`, `landing-mobile.png`, `booking-mobile.png`).
  - Verified PostgreSQL concurrency deadlock resolution in `backend/app/modules/reservations/service.py` (`.with_for_update(of=Room)`), hardened raw GiST concurrency test assertion in `backend/tests/test_reservations_t04.py` (`40P01`/`23P01` when intentionally bypassing `Room` row locking while keeping `service_worker` strict with zero deadlocks), and pinned clock window in `backend/tests/test_hardening_t15.py` against UTC minute-rollover flakes.
- Verification:
  - `backend/scripts/secret_scan.py`: passed (`0` exposed secrets across tracked files).
  - Frontend: `npm run typecheck` (`0` errors), `npm run build` (`16/16` routes), and `npx playwright test` (**`7 passed in 16.9s`**).
  - Backend: `tests/test_stays_t05.py` (**`3 passed in 80.10s`**) and `tests/test_reservations_t04.py tests/test_hardening_t15.py` (**`4 passed in 120.03s`**) passed cleanly after final test edits; prior combined suite (`task-2990`) passed `28/29` across T03–T16 suites with the sole `test_stays_t05` DNS glitch now verified green.
- Remaining manual step before merging `feat/role-based-ux-redesign` -> `main`: Configure `CORS_ORIGINS=https://stay-os-eight.vercel.app` and `FRONTEND_BASE_URL=https://stay-os-eight.vercel.app` in Render environment settings so live Vercel preview/production requests pass CORS preflight.

### Release Verification & Main Deployment
- Date: 2026-12-16
- Release commit merged to `main`: `108d4dce56c60d178cbb9b50201981422bcb1328` (merging `feat/role-based-ux-redesign` after `2af1729`)
- Pre-merge Verification:
  - Branch diff & migration review (`origin/main..HEAD`): 50 changed files verified cleanly; `alembic heads` at `0013 (head)` (`0013_add_manager_role.py` backward-compatible additive `'manager'` check-constraint update); `secret_scan.py` passed (`0` exposed secrets).
  - Clean full backend suite against isolated `TEST_DATABASE_URL`: **`48 passed in 1375.97s`**.
  - Repeated reservation concurrency verification (`test_concurrent_overlapping_bookings_with_independent_db_connections`): **2/2 consecutive runs passed** (`50.60s` and `63.79s`).
  - Frontend build & mocked Playwright verification (unchanged since `60533d0`): `npm run typecheck` (`0` errors), `npm run build` (`16/16` routes), `npx playwright test` (`7 passed in 16.9s`).
  - Updated `README.md` with captured `docs/screenshots/*.png` previews and explicit distinction between mocked browser tests and live deployment verification.
- Post-push CI & Live Deployment Verification:
  - GitHub Actions on `108d4dc`: `backend` (`success`) and `frontend-and-e2e` (`success`).
  - Live Render API (`https://stayos-api-p5sf.onrender.com`): `/health` (`200`, after initial cold-start wake), `/health/ready` (`200`, `postgres=ok`, `extensions=["btree_gist","vector"]`, `redis=ok`), `OPTIONS` CORS preflight (`200`, `access-control-allow-origin: https://stay-os-eight.vercel.app`), and public availability `/api/v1/public/banyan-courtyard-demo/availability` (`200`, `"The Banyan Courtyard (Demo)"`, CORS header present).
  - Live Vercel Frontend (`https://stay-os-eight.vercel.app`): `/` (`200`, serving redesigned `"Intelligent hospitality"` landing page and `"Book a Stay"` CTA), `/booking/banyan-courtyard-demo` (`200`), and `/login` (`200`).
- Manual follow-up for operator: Confirm Render `FRONTEND_BASE_URL` / `CORS_ORIGINS` and Vercel `NEXT_PUBLIC_API_BASE_URL` / Supabase redirect URLs are kept aligned if custom domains or additional preview origins are added, and exercise an authenticated staff/owner login + QStash schedule check in the browser when seeding/demonstrating the hosted instance.

### Premium Product Experience Phase A — Targeted Audit and Foundations

- Date and branch: 2026-12-16, `codex/premium-product-experience` from `5d11850`.
- Release check: GitHub `main` resolves to `5d11850` with a successful Vercel status. The opened production landing matched the local release source, and public booking and login returned `200`. Render reports a successful deployment of `108d4dc`. The delta from that commit to `5d11850` changes only `README.md` and `PROGRESS.md`. Render `/health` returned `200` on retry after one 45-second timeout. `/health/ready` reported PostgreSQL, pgvector, btree_gist and Redis ready. CORS preflight and the public availability read both returned `200` and allowed the Vercel origin. The sampled date range returned 11 available rooms across Standard and Deluxe. This is an availability result for those dates.
- Public and guest audit: Landing capabilities were presented as text cards with technical copy and no imagery or product capture. Booking guessed amenities from room names and minted a fresh idempotency key on every submit, so a retry after a lost success response could not recover the original confirmation by key. The guest portal already has QR access, service shortcuts, a folio, citations and confirmation cards. A dedicated hotel guide and clearer request history remain open.
- Operations audit: The owner page already reads revenue, collections, occupancy, rates, ratings and response metrics, with static bars and no daily booking series in the current API response. The manager and department pages subscribe to existing WebSockets. The manager computes its shift date in UTC and counts all outstanding arrivals and departures on or before that date in its summary. Reception uses a reservation list and filters. A calendar and clearer kitchen age and task urgency indicators remain open.
- Authentication audit: Supabase password login is followed by backend `/me` membership resolution, and APIs enforce role and hotel scope. The existing client catches an expired token when resolving `/me`. It stores the token before membership lookup completes, and a `401` on other staff calls does not update the auth provider until it rechecks the session. Guest exchange configures an HTTP-only session cookie and a CSRF cookie. Real staff login, mobile QR and live WebSocket behavior still require an authorized demo account or stay to exercise.
- Seed audit: `backend/app/db/seed.py` defines 1 demo hotel, 12 rooms, 2 categories, 3 reservation/guest fixtures, 3 menu items, 3 inventory items, 2 knowledge PDFs and 6 deterministic-UUID memberships. The default seed provisions membership rows but does not create matching Supabase Auth users. It accepts an actual Supabase user UUID for owner onboarding. Hosted totals for protected records require an authenticated count audit. No database writes were performed.
- Implementation: Loaded bundled Geist for the application and used Georgia for the landing heading. Kept the hospitality palette and introduced a darker gold text token, shared control/panel radii, a subtle panel shadow and a two-tone keyboard focus ring. Accent buttons now use ink on gold (5.52:1), and dark gold on white is 6.42:1. The public landing lazily loads GSAP and ScrollTrigger, with desktop-only Lenis for fine pointers. It keeps content visible throughout the optional effects, disables enhancements for reduced motion, and tears them down on preference changes and route navigation.
- References and licenses: Used design patterns as reference and kept the existing StayOS primitives. [Kiranism](https://github.com/Kiranism/next-shadcn-dashboard-starter) and [shadcn/ui](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md) are MIT. [Tremor](https://github.com/tremorlabs/tremor/blob/main/LICENSE) is Apache-2.0. [Square UI](https://github.com/zerostaticthemes/square-ui/blob/master/LICENSE.md) restricts repository redistribution. No template source was copied. New package licenses are [Geist OFL 1.1](https://github.com/vercel/geist-font), [Lenis MIT](https://github.com/darkroomengineering/lenis) and [GSAP Standard](https://gsap.com/standard-license/).
- Verification: `npm.cmd run typecheck -- --incremental false` passed. `npm.cmd run build` passed with 16/16 routes using the same placeholder public Supabase settings as CI. Playwright `marketing-motion.spec.ts`, `auth-and-roles.spec.ts`, and `core-journey.spec.ts` passed **5/5 in 28.4s** against the local production build. The auth and core journey tests use mocked APIs. The motion test checks reduced-motion changes, keyboard scrolling, narrow viewports and teardown on navigation. The sandbox blocked existing generated caches (`EPERM` on `tsconfig.tsbuildinfo`, `.next/trace` and `test-results/.last-run.json`). Non-incremental TypeScript validation and approved reruns resolved these errors. Distributable notices are in `frontend/public/third-party-notices.txt`.

### Premium Product Experience Phase B — Landing, Booking and Guest Portal

- Branch: `codex/premium-product-experience`. Reworked `frontend/app/page.tsx` around the property’s editorial hero, direct booking and staff sign-in, capabilities, the guest journey and actual app screenshots captured with synthetic records. Marketing-only GSAP now handles the hero image entrance alongside the existing reduced-motion-aware text and feature reveals.
- Booking at `frontend/app/booking/[slug]/page.tsx` uses the live property name, room capacity, nightly rate and quote from the API. Demo-only artwork and amenities are restricted to the fictional property. Changed search criteria invalidate the active quote until the next successful search. Superseded availability requests are cancelled and the server-confirmed booking reference receives focus.
- Booking retries use the original `Idempotency-Key` for the same hotel and exact normalized request while the form is open. A changed request receives its own key. The in-memory lookup avoids persisting guest contact details. A lost response leaves the form available for retry. Reservation concurrency protection and pricing remain server-side.
- Guest at `frontend/app/guest/page.tsx` has a room and stay summary, service shortcuts, activity, linked folio, and mobile navigation with a hotel guide entry. Guide prompts query the existing knowledge endpoint and render returned citations. Guest credentials, WebSocket synchronization, AI messages and explicit confirmation still use the existing APIs.
- Demo artwork is in `frontend/public/demo/banyan-courtyard.webp`, `banyan-standard.webp`, and `banyan-deluxe.webp`. Built-in ImageGen prompts requested architectural travel photography for a fictional Indian courtyard property with a mature banyan, stone arches and afternoon light, plus a warm plaster-and-cane Standard room and a wider Deluxe room with a garden-facing arch. Each requested original imagery free of people, signage and branding. The UI identifies these assets as illustrations. `owner-overview.webp` and `manager-hub.webp` are optimized copies of actual app captures with synthetic fixtures.
- Verification: Standalone TypeScript validation passed and the final production build compiled and typechecked all **16 routes**. Targeted Playwright (`booking-retry`, `core-journey`, `marketing-motion`) passed **3/3 in 19.7s**. The mocked journey covers hotel-guide citations and explicit paid-action confirmation, including an unauthorized outcome that displays no success badge. The retry test verifies changed payloads get a new key and the original request recovers its original reference after a lost response. The first test run matched both the form alert and Next.js route announcer. Scoping the selector to the form resolved the failure.

### Premium Product Experience Phase C — Owner and Shift Workspaces

- Owner analytics now includes tenant-scoped booking creation counts by hotel-local date, current cancellation counts for those bookings, and task completion and response time by department. The executive UI uses an interactive, keyboard-operable chart and a department summary. It uses monthly buckets for ranges longer than 45 days and keeps the underlying counts intact. Existing financial calculations and the owner-only route remain in place.
- Verified memberships now include the hotel timezone. The manager shows today's arrivals and departures separately from carried-over work, active stays, rooms out of service and overdue tasks ordered by deadline. Front desk has a filterable seven-day reservation calendar plus a server-checked available-room count for the selected night.
- Kitchen uses incoming, preparation, ready and history lanes, with live order age and oldest open tickets first. Housekeeping and maintenance have role-specific progress actions and an urgency filter based on actual deadlines and escalations. Existing WebSocket paths and backend authorization are retained.
- Verification: Production build and TypeScript passed with **16 routes**. Playwright role and responsive suites passed **6/6 in 56.1s**, followed by **1/1 in 6.0s** for the new front-desk date selection and live availability contract. The backend analytics fixture passed with bookings straddling UTC midnight and different department response times. The first manager test run failed because its exact `/me` fixture lacked the new timezone field. After updating that assertion, both manager tests passed in **85.32s** against the isolated test database.

### Premium Product Experience Phase D — Demo Dataset and Controlled Onboarding

- Added a deterministic seed with offline dry run, a read-only baseline inspector, and separate controlled onboarding, operational fixture, and knowledge commands. The dry run reports 80 fictional guests, 120 reservations, 6 active stays, 106 orders, 50 requests and tasks, 90 invoices, 40 feedback rows and 30 in-app notices. Existing catalogue entries are reused. Fixture insertion is transactional, detects replays and works around existing room dates. The demo target is checked against `TEST_DATABASE_URL`, including Supabase pooler and direct connection aliases for the same database.
- The configured app database reported 12 rooms, 2 room types, 4 guests, 4 reservations, 0 stays, 3 menu items, 3 stock items, 5 memberships, 1 in-app notice and 4 document versions. Two ready documents use sentence-transformers and two older deterministic versions are superseded. The knowledge command atomically switches the known fictional policies to FastEmbed, preserves superseded versions and refuses unknown or edited ready content.
- The seed CLI validates the six expected confirmed Supabase Auth identities and uses existing controlled membership onboarding. Staff login now holds the access token in memory until `/me` verifies membership, uses the chosen property's role for its redirect, and clears the current session on `401` from protected staff API calls. The guest QR exchange and staff tenant checks still use the existing backend contracts.
- Instructions, proposed changes and approval gates are in `docs/premium-demo.md`. The generated Courtyard Suite illustration in `frontend/public/demo/banyan-suite.webp` uses a fictional terracotta-arched sitting nook and king room overlooking a banyan canopy. The asset is labelled as demo imagery.
- Frontend verification: Production build generated **16 routes** and the targeted auth, booking retry and guest browser tests passed **5/5 in 12.4s**. The seed dry run and rollback-based PostgreSQL operations/duplicate test passed. The initial combined knowledge regression lost its PostgreSQL connection during cold FastEmbed initialization. The CLI and test now prewarm the model before opening the migration transaction. Hosted onboarding, seed writes and knowledge version changes remain pending approval.
- Final seed validation passed **3/3 in 67.30s**, including a rollback-based PostgreSQL apply and retry, atomic replacement of the two legacy ready documents, and hybrid retrieval grounded in the new FastEmbed policy set.

### Premium Product Experience Phase E — Release Verification and Demo Documentation

- Created the dark hosted-architecture diagram at `docs/assets/architecture.svg`. It follows the current Vercel, Render, Supabase, Redis, QStash, FastEmbed and Groq implementation. Updated `README.md` and captured six actual app screenshots at desktop, tablet and mobile sizes using synthetic API fixtures. The landing page previews use optimized copies of the latest owner and manager captures.
- Final TypeScript and Playwright passed. The full frontend browser suite passed **10/10 in 20.0s** against the local production build, including keyboard/native scroll fallback, reduced motion, booking retry, guide citations, paid-action confirmation, role routing and calendar filters. The production build generated **16 routes**. The six compressed demo assets total approximately **618 kB** before responsive image delivery.
- Live release check: GitHub `main` was `5d11850` with a successful Vercel status. Landing, login and booking returned `200`. Render `/health` and `/health/ready` returned `200` after two initial timeouts, with PostgreSQL, pgvector, btree_gist and Redis ready. The Vercel-origin credentialed CORS preflight and public availability returned `200`; 11 rooms were available for the sampled stay. `/api/v1/me` and `/api/v1/guest/me` denied anonymous access with `401`, and anonymous guest WebSocket negotiation returned `403`.
- One real Groq `openai/gpt-oss-20b` question used FastEmbed `all-MiniLM-L6-v2` (384 dimensions) and PostgreSQL hybrid RRF in an isolated test transaction. It returned the fictional 7:30–10:30 breakfast hours with a citation. The local process working set was 96.1 MB before and 244.4 MB after FastEmbed initialization. The test transaction rolled back. Render memory under a loaded live workload remains unmeasured.
- The QStash signature and rotation integration tests passed. The configured QStash account returned `200` for schedule and delivery-log reads, with zero schedules matching the live Render callback destinations. Hosted automation registration, the demo seed and controlled accounts require approval and the verified target. Positive live staff login, mobile QR exchange and authenticated hosted WebSocket synchronization require a real demo account and stay.
- The guest credential and cookie backend tests passed **3/3**. The first isolated real-time verification lost its PostgreSQL connection while looking up the test booking idempotency key (`psycopg.OperationalError: server closed the connection unexpectedly`). The focused `python -m pytest tests/test_realtime_t08.py` rerun passed **1/1 in 70.07s**, covering authorized staff and guest sockets, Redis publication, tenant denial and reconnect. The local secret scanner reported zero exposures in tracked files, and all README screenshot and diagram links resolved.

### Review questions

- **Phase B:** Booking replay keys live in the active form, which avoids retaining guest contact details across reloads. What should the client retry after a lost reservation response? Which request changes make that a different booking attempt?
- **Phase C:** Long chart ranges group bookings by month and shorter ranges show daily detail. How do you compute the hotel-local booking date from a UTC timestamp? Where must the system enforce owner-only analytics access?
- **Phase D:** A single transaction switches the ready document set, so its embeddings use one version when readers see the new set. How would you prove a retry cannot duplicate a seed batch? Why is a confirmed Supabase identity insufficient without a hotel membership?
- **Phase E:** The grounded Groq smoke uses one fictional question to limit live calls. What additional evidence would verify a live guest WebSocket end to end? How would you distinguish a QStash configuration problem from a signature verification problem?

### Final release preflight

- Fetched `origin/main`. GitHub `main` remained at `5d11850`, with successful backend, browser, and Vercel checks for that revision. The premium changes started this release as a local working tree on `codex/premium-product-experience`. No deployment or migration files changed in the candidate. Alembic head and the inspected database are at `0013`.
- The first Render probes returned gateway errors or timed out. Sequential retry returned `200` for health and readiness with PostgreSQL, Redis, and both required extensions ready. Public availability returned 11 rooms. It matched the configured database's room IDs, the credentialed CORS preflight allowed the exact Vercel origin, and anonymous staff and guest requests returned `401`. The deployed Vercel Auth project also matches the configured database's Supabase project reference.
- A read-only inspection found one hotel with 12 rooms, 2 room types, 4 guests, 4 reservations, 0 stays, 3 menu items, 3 inventory items, 1 notification, and 4 knowledge document versions, two of which are ready. Three bookings match the original synthetic fixtures. The fourth public booking lacks a fixture marker and contact details, so its synthetic provenance and the `stayos-dev` project label require operator confirmation before applying writes. `DATABASE_URL` and `TEST_DATABASE_URL` identify distinct databases.
- Confirmed all six intended Supabase Auth accounts already exist. None has its requested active StayOS membership. The five legacy membership records have no corresponding Supabase Auth user. The configured regional QStash endpoint returned `200` with an empty schedule list, so no schedule identifiers need replacing.
- Reviewed the candidate authorization and migration diffs. The release secret scan included tracked and nonignored candidate files and returned zero findings. All seven README media links resolved. Reused the premium branch's previously recorded 16-route production build, 10 mocked Playwright passes, and targeted checks. The 48 backend passes are from the earlier baseline.

#### Release checkpoint on 2026-12-17

- The operator confirmed the inspected Supabase project is `stayos-dev`. The operator is checking the provenance of the fourth booking, and the synthetic-only safety check remains open. The hosted seed, membership changes, schedule registration, merge, and deployment are on hold. The premium application candidate was committed locally as `2a13928`.
- The dated read-only allocation check used the hotel's current date and existing reservations. It found space for 84 historical reservations, 6 active stays, and 30 confirmed arrivals. Rooms 205 and 206 both passed the suite eligibility check. Current counts remained 4 guests, 4 reservations, 0 active stays, and 0 staff tasks, with no negative inventory or invalid reservation dates. Both ready legacy documents matched the expected synthetic policy checksums.
- All six confirmed Supabase accounts passed the seed's read-only identity check. There are still zero matching active role memberships. The five legacy active memberships match the deterministic fixture IDs and have no Auth user. The live QStash endpoint returned `401 invalid_qstash_signature` for an unsigned callback before executing any job. The four proposed schedules total 149 deliveries per day before retries, within Upstash's published 1,000-message daily free limit.
- To verify the outstanding booking, open `stayos-dev` in Supabase, go to Table Editor, and open `public.reservations`. The original fixtures are `STY-DEMO-101`, `STY-DEMO-102`, and `STY-DEMO-201`. Inspect the remaining Banyan Courtyard booking privately and confirm whether it was created as a test. Leave the row in place.
- **Tradeoff:** Keeping the current data intact preserves the ability to verify its provenance before adding fixtures. What evidence connects a live application to a specific database without exposing connection credentials? Why does an unsigned callback rejection establish a different property from a successful signed delivery?

#### Hosted demo seed on 2026-12-17

- The operator confirmed the `stayos-dev` target and the synthetic provenance of the fourth booking. All four original reservations were preserved. Controlled onboarding linked the six existing, confirmed Supabase Auth accounts to their intended hotel roles. Five legacy fixture memberships were retained and marked inactive after confirming they had no Auth users or open assignments.
- The seed produced 12 rooms in three categories, 84 guests, 124 reservations, 90 stays including six active, 24 menu items, 30 inventory items, 106 orders, 50 service requests, 50 staff tasks, 90 invoices, 84 payments, 40 feedback records and 31 notifications. The seed replay detected the existing batch, and the knowledge replay created zero documents.
- Eight ready policy documents use FastEmbed `all-MiniLM-L6-v2` (384 dimensions) across ten indexed chunks. Four older versions were retained as superseded. A separate read-only audit found zero overlapping live reservations, chronology errors, unready occupied rooms, unmatched invoice totals, negative inventory, invalid task assignments or transitions, incompatible ready embeddings, or unvalidated public constraints. Alembic remained at `0013`.
- TypeScript, the tracked-file secret scan, the patch whitespace check, and two selected seed tests passed. The earlier 16-route build and ten mocked browser passes cover the same application source.

#### Public release verification on 2026-12-17

- Application commit `1eb74b2` was fast-forwarded to `main`. Both GitHub Actions jobs passed, Vercel served the premium landing, and Render reported a successful deployment and healthy PostgreSQL and Redis. The desktop landing screenshot was captured directly from production. [GitHub Actions run](https://github.com/26rao/stayOS/actions/runs/50063662864)
- The live Vercel-origin CORS preflight returned `200` and an unapproved origin received `400`. Anonymous staff and guest session requests returned `401`. The guest WebSocket upgrade returned `403`. Guest mutations without a CSRF token or from an unapproved origin returned `403`. An invalid QR credential returned `401` without issuing cookies. The sampled dates returned eight real room offers. A synthetic reservation returned `201`, replayed an identical response with `200`, and rejected a changed payload under the same key with `409`. The database contains one reservation for the key, bringing the total to 125. Its outbox event was processed in 2.1 seconds with zero retries.
- A read-only owner analytics query against the demo database produced 22.41% occupancy, ₹4,847.11 ADR, ₹1,086.11 RevPAR and ₹1,125,090 in collected payments for the 90-day sample. This exercised the backend service. The signed-in owner dashboard walkthrough is pending.
- The public booking assistant returned the 7:30–10:30 breakfast hours and cited the current Dining, Wi-Fi & Housekeeping Guide. The hosted run recorded real Groq `openai/gpt-oss-120b` token usage and a successful policy retrieval. Interactive staff login, guest QR and cookies, guest concierge actions, and authenticated WebSocket exercise remain in the [signed-in walkthrough](docs/premium-demo.md#signed-in-live-walkthrough).
- Four QStash schedules were registered and listed with their expected destination paths. The first real signed low-stock callback reached Render and returned `401 invalid_qstash_signature` with a body digest mismatch. QStash retried delivery. The verifier previously accepted only unpadded digest strings, while Upstash can sign a padded base64url digest. [Upstash signing format](https://upstash.com/docs/qstash/features/security)
- Added a focused regression for both encodings. The padded case reproduced the failure before the fix. Both cases passed after the fix and each still rejected a request with altered raw bytes. These targeted tests used no database.
- The compatibility fix shipped in `b48f418`. GitHub Actions reported success for `backend` and `frontend-and-e2e`, and Render and Vercel both reported successful deployments. Render readiness after the deploy confirmed PostgreSQL, `btree_gist`, pgvector and Redis. [Release commit checks](https://github.com/26rao/stayOS/commit/b48f41885662f933182b4af8fd26a6a481b08922/checks)
- The original QStash message reached `DELIVERED` with HTTP `200` after retrying against the compatible build. Four low-stock alerts were persisted for four qualifying inventory items. A second signed message returned `200` and left the count at four unique alerts. The registered schedules are unpaused with three retries each. Their base volume is 149 deliveries per day. Arrival reminders trigger at 08:00 UTC and evaluate tomorrow's arrivals in the property's own time zone. [Upstash free-tier limits](https://upstash.com/pricing/qstash)
- Live scope covered delivery recovery, low-stock deduplication and successful inline publication for one booking. Positive staff and guest WebSocket sessions, populated outbox catch-up, and loaded Render memory usage remain unmeasured on the hosted instance. The isolated CI suite covers the callback jobs, authorization and real-time integration paths.
- **Tradeoff.** The verifier accepts exactly the optional padding for a SHA-256 digest. Keeping the raw bytes in the comparison also means a JSON whitespace change fails verification. Why do a fresh signed retry and a database count establish different properties? Where should duplicate-notification protection live when callbacks can be redelivered?

### Hospitality refinement

- Reproduced the existing demo arrival rejection in a read-only transaction using the deployed check-in logic. On December 17 hotel-local time, the only arrival due was in room 101, which returned `409 room_not_ready` with state `dirty`. The live PostgreSQL exclusion definition remained `[arrival, departure)` for confirmed and checked-in reservations. The audit found no open prior stay for that arrival. The specific original request cannot be correlated without its request ID.
- Kept booking availability, the exclusion constraint, rate snapshots and the normal/AI booking services. A waiting booking now rechecks its idempotency key under the room lock. Check-in locks the reservation and room, checks current occupancy before admitting a turnover arrival, and reports eligibility to front-desk roles. Cancellation serializes against check-in. Reissuing a guest code revokes unused codes, and exchange locks each credential so it can be consumed once.
- Replaced the reception date tiles with a room timeline, date and room-category controls, and scoped reservation details. The timeline shows current out-of-service status because the schema has no dated maintenance blocks. Added a room-only QR download, copyable portal link, expiration, and a one-time access panel after check-in. The calendar reference attachment was unavailable in this chat.
- Kept verified demo room rates and capacities at Standard ₹3,500 / 2 guests, Deluxe ₹5,500 / 3, and Courtyard Suite ₹7,250 / 4. Added room descriptions, print layouts for confirmation and folio, and the guest dining review. Dining displays current menu and recipe stock availability and retains transactional deductions. The menu has no verified dietary labels. The portal directs dietary questions to reception. A public reservation lookup would need a guest verification mechanism, so the confirmation and signed-in stay remain the supported views.
- The demo audit found six active stays, four departures within three days, four open housekeeping tasks, six maintenance tasks, five kitchen orders awaiting fulfillment, four low-stock items, 40 feedback records and 90 invoices. The focused [arrival plan](docs/premium-demo.md#day-of-demo-arrival) proposed one ready room 203 reservation for December 17–18 at ₹5,500 and one synthetic guest, without refreshing existing fixtures. The operator approved this exact change after local verification.
- Screenshots from the local production build use synthetic API fixtures. [Reception timeline](docs/screenshots/reception-timeline.png) · [Guest dining on mobile](docs/screenshots/guest-dining-mobile.png)
- The production build generated 16 routes and standalone TypeScript passed. Four targeted Playwright tests passed in 28.7 seconds, covering booking retry and print layout, the reception timeline and QR panel at desktop and mobile widths, dining image and cart, and role routing. These browser tests used synthetic API fixtures.
- Thirteen distinct targeted PostgreSQL checks passed across the initial and focused reruns. They covered range exclusion, concurrent booking and replay, same-day turnover, role and tenant denial, QR credential replacement and single use, assistant confirmation after a competing booking, recipe-aware availability, and the focused demo seed replay. The disposable PostgreSQL instance did not have pgvector, so its knowledge migration and the full FastEmbed seed integration were outside this run. The hosted vector index was unchanged.
- After approval and green local checks, applied the one synthetic room 203 arrival for December 17–18 through the existing booking service. `STY-E2DCD68F` was eligible for check-in at verification. Replay returned `already_seeded` and added zero rows. The final database snapshot showed 128 reservations and 88 guests after an increase of one each. The original `STY-EAD09EA8` reservation was still present. The refinement branch was kept off the deployed application.
- The live availability API excluded room 203 for December 17–18 and the longer December 17–19 range. A date-only database check confirmed that another reservation already starts on December 18 and does not overlap the approved stay. The following-night search correctly excluded the room for that separate booking.
- Generated `frontend/public/demo/banyan-dining.webp` with built-in ImageGen from a prompt for a photorealistic boutique courtyard breakfast with dosa, fruit and chai in natural light, without people, text or logos. The interface labels it as illustrative.
- **Tradeoff.** The timeline uses reservation dates for planning and separately reports the room's current readiness. This lets reception sell the same night after checkout without implying the room is already clean. Why must the room occupancy lookup occur after locking the room? How does reissuing an unused access code differ from revoking an authenticated guest session?

### Hospitality refinement release

- Fast-forwarded `main` to the approved application commit `bd515ec` on December 17, 2026. The diff and secret scan passed, and the candidate contains no schema migration, deployment configuration or workflow changes. Render and Vercel both reported successful deployments of the application commit. The GitHub Actions `backend` and `frontend-and-e2e` jobs passed. [CI run](https://github.com/26rao/stayOS/actions/runs/50077738354)
- Verified `TEST_DATABASE_URL` as a separate Supabase PostgreSQL project with pgvector and `btree_gist`. Reused the existing FastEmbed integration in a rollback transaction against migration `0013`. Real 384-dimensional ingestion, incompatible-version replacement, hybrid retrieval and idempotent seed replay passed. The before-and-after test row counts matched. The 13 targeted PostgreSQL checks, standalone TypeScript validation and 16-route production build were reused for the unchanged application commit.
- Render health and readiness returned `200` with PostgreSQL, pgvector, `btree_gist` and Redis available. Credentialed CORS preflight passed for Vercel, the unapproved origin returned `400`, anonymous calendar access returned `401`, and public room QR context returned `200` with room-only fields. The release code produced a valid room 203 QR SVG and the expected calendar eligibility on a read-only connection to `stayos-dev`.
- Confirmed all four existing QStash schedules are unpaused with the configured destinations and cron expressions. Retained logs showed four successful overdue-task deliveries and two successful outbox deliveries. This release did not register, replay or reschedule any QStash jobs.
- Verified `STY-E2DCD68F` still confirmed and ready for check-in in room 203 at its original ₹5,500 rate. The prior `STY-EAD09EA8` reservation also remains present. Demo counts stayed at 128 reservations, 88 guests and 90 invoices. The release performed no hosted seed or demo database writes.
- Four Playwright tests passed against deployed Vercel with synthetic API fixtures. They verified the front-desk timeline, check-in rejection message, QR panel and code reissue controls, mobile dining and order review, booking retry and printable confirmation, and role routing. The refreshed [mobile booking screenshot](docs/screenshots/booking-mobile.png) uses real public availability. The [reception](docs/screenshots/reception-timeline.png) and [dining](docs/screenshots/guest-dining-mobile.png) screenshots show deployed UI with fixtures.
- The signed-in production check-in, credential exchange, guest order and checkout still require the operator's demo accounts. Use the existing booking while its check-in window remains open. [Signed-in walkthrough](docs/premium-demo.md#signed-in-live-walkthrough)
- **Tradeoff.** Using fixtures on the deployed frontend verifies the published UI without creating new demo activity. Why does a read-only room QR prove a different property from exchanging a guest credential? What checks tie a deployment status to the version actually served by the public URL?

### Reservation recovery

- **Phase 1.** Existing reservations support one room and one independent idempotency key. Added a nullable tenant-scoped booking-group link and a unified confirmation while retaining room-level reservations and folios. Availability recovery ranks distinct same-date room allocations by total, room count and unused capacity. Confirming an option locks rooms in stable order and commits the group, reservations and outbox events together. The booking page asks the customer to select and confirm the allocation.
- **Phase 2.** Recovery loads nearby availability in one bounded inventory query, preserves the requested number of nights, and returns up to three alternatives in distance order. The window defaults to seven days in either direction and excludes past hotel-local dates. Selecting a date reruns availability for the same party size.
- **Phase 3.** Extra beds default off. Added owner-scoped category and shared-bed settings, peak nightly inventory checks, explicit occupied-room limits, and a price snapshot that existing folios can read. Bed reservations and policy changes serialize on the hotel row, so separately booked rooms cannot claim the same last bed. The UI shows the extra-bed charge before confirmation.
- **Phase 4.** Recovery can cover the entire party with two contiguous room segments and one transfer. The same group transaction books both segments and retains room-level confirmations. A per-property stay limit defaults to 90 nights. Nights and prices use date arithmetic across month and year boundaries. Transfer copy asks guests to coordinate separately with reception.
- **Phase 5.** The booking assistant searches and prepares options through the deterministic reservation service. Confirmation requires the exact pending action and conversation, and revalidates availability and price through group checkout. Reception can find all rooms by their group reference. The read-only demo audit found real group and split examples, so the proposed seed is limited to optional Deluxe extra-bed policy and shared stock. [Demo dry run](docs/premium-demo.md#reservation-recovery-dry-run)
- **Verification.** Sixteen targeted PostgreSQL tests passed on the confirmed isolated `TEST_DATABASE_URL`. After final changes, four focused tests passed again, covering shared beds in room combinations, date coverage, and assistant preparation replay and confirmation. TypeScript, the 16-route production build, and four mocked Playwright tests passed. The secret scan reported zero findings. Alembic generated the additive `0013` to `0015` SQL, and the local test run applied both migrations. Assistant tests used the deterministic planner.
- **Hosted state.** The demo was read at migration `0013` with both protected reservations present. The existing rates and bookings already cover the December 30 group and December 22 split-stay examples. The dry run proposes a Deluxe limit of one paid extra bed at ₹800 nightly and shared stock of two. Hosted configuration and deployment require approval.
- **Tradeoff.** Recovery limits split stays to one transfer to keep the plan clear for guests and reception. Why must a group lock rooms in the same order as any competing group? How does a shared-bed booking on the next date avoid counting beds that the prior guest releases that day?

### Reservation recovery release

- Released the approved `58d933b` application on December 18, 2026. Render and Vercel deployed it successfully. Two test-only follow-ups fixed the legacy test database reset and isolated the recovery test's Redis rate-limit counters. Both providers also deployed the application-identical `7831ce1` follow-up. GitHub Actions passed with 61 backend tests, one skip, 12 Playwright tests, TypeScript validation and the production build. The secret scan reported zero findings. [Release CI](https://github.com/26rao/stayOS/actions/runs/50228004089)
- Verified a private pre-migration PostgreSQL archive for `stayos-dev` by checksum, archive listing and full `pg_restore` read. Rehearsed the `0013` → `0014` → `0015` upgrade on populated, isolated test data. After the hosted upgrade reached `0015`, row fingerprints matched all original reservations, stays, invoices, invoice lines, payments, memberships, guests and rooms. This includes 128 reservations, 90 stays, 90 invoices, 84 payments, 11 memberships, 88 guests, and both protected demo reservations. [Recovery procedure](docs/deployment.md#reservation-migration-recovery)
- The populated PostgreSQL rehearsal verified a legacy paid invoice, atomic group creation and replay, individual room cancellation with the sibling reservation preserved, room QR credential exchange, extra-bed folio pricing, `manual_demo` settlement, checkout revocation and the legacy single-room flow. These mutations ran only on isolated test data.
- Applied the approved policy to The Banyan Courtyard. Deluxe has base occupancy three and a maximum of four with one extra bed at ₹800 per night. The property shares two beds and retains a 90-night maximum stay. No hosted reservations or seed records were created.
- The live API returned a two-room cross-year quote for four guests at ₹14,000 and an eligible Deluxe extra-bed quote at ₹12,600. It also returned three nearby-date alternatives for 16 guests and a 14-night, one-transfer quote with every night covered. Render reported PostgreSQL, pgvector, `btree_gist` and Redis ready. The Vercel origin passed CORS preflight, and an unapproved origin was rejected. [Exact dates and totals](docs/premium-demo.md#reservation-recovery-dry-run)
- A mobile Playwright run against Vercel used the live API to show the group and extra-bed prices and open the group checkout review without a booking request.
- Real Groq inference ran in isolation with `openai/gpt-oss-20b` and on Render with `openai/gpt-oss-120b`. The hosted run used 544 prompt tokens and 143 completion tokens, returned the same two-room quote as the public availability engine, and produced no pending booking action. Deterministic tests covered explicit confirmation and revalidation. Signed-in production check-in and folio writes were left to the operator for an authorized booking. [Signed-in walkthrough](docs/premium-demo.md#signed-in-live-walkthrough)
- Confirmed the four existing QStash schedules are active. Retained provider logs showed HTTP 200 for the outbox, overdue-task and low-stock callbacks. The daily arrival reminder stayed active, and its latest callback was outside the retained evidence reviewed. [QStash delivery log reference](https://upstash.com/docs/qstash/api-reference/logs/list-logs)
- **Tradeoff.** A shared reference supports group checkout and retry while reception can manage room-level credentials and folios independently. Why does inventory need a hotel-level lock for extra beds? What data would a downgrade past `0014` lose after a group has checked in?

### Guest-access release candidate

- The physical screenshot showed a credential rejection. The read-only hosted investigation found zero guest credential rows for The Banyan Courtyard, so the individual code could not be matched to a consumed, expired or replaced record. Render returned HTTP 200 during the refinement inspection. During the prior audit it returned a separate HTTP 502 with `x-render-routing: no-deploy`, which produced the generic browser transport banner.
- Moved guest HTTP onto the frontend origin with HttpOnly session cookies and the existing backend CSRF checks. Response cookie preparation now precedes the exchange commit. The browser checks its session before navigating, prevents duplicate submissions, and gives actionable reissue instructions. Guest WebSockets use short-lived, single-use tickets over the existing Render and Redis connection. Locking the portal revokes the current session.
- Added the branded, room-only printable QR card. Reception can still download the SVG, copy the room link and reissue a one-time code. The print layout excludes the credential and front-desk data. ZXing decoded all 12 SVGs generated from the hosted room inventory using the production Vercel origin. Each decoded URL contained only the expected room and hotel.
- Six targeted PostgreSQL and deployment tests passed. One guest WebSocket ticket test passed with an in-memory Redis double. Two targeted Playwright tests passed with fixtures for reception and login. A separate Chromium run used real Next.js, FastAPI and isolated PostgreSQL at a 320 px mobile viewport with browser storage blocked. It verified exchange, refresh, invalid room and replay rejection, CSRF, and session locking. WebKit was unavailable. [QA evidence](docs/live-qa-report.md#guest-connectivity-and-mobile--partial)
- Read-only hosted inventory remains on Alembic `0015`. It had 131 reservations, 91 guests, 90 stays including six active, and both protected reservations. There were three more reservations than at the prior release snapshot. Their origin was outside this inspection. The candidate introduces no migration or hosted data mutation. A hosted reset still requires a backup, isolated rehearsal, verified selection and explicit approval.
- **Tradeoff.** The guest gateway adds one HTTP hop so a mobile browser can keep the session under the hotel portal's own origin. Why can a browser reject a cross-site cookie despite `SameSite=None; Secure`? Why can a single-use code still be consumed if a response is lost after PostgreSQL commits?

### Approved live QR retest

- Published approved commit `634cffc` on `origin/codex/final-product-refinement`. Vercel's Git integration reported a successful preview for the exact commit. The checked `origin/main` remained at `c9d23e4`, and no migration or deployment configuration changed in the candidate.
- At the pre-deployment check the latest Render deployment reported to GitHub was `7831ce1`, with PostgreSQL and Redis readiness returning HTTP 200. Render dashboard sign-in is required to trigger the approved backend version. Vercel production promotion and the reception-issued code, mobile refresh and guest WebSocket checks remain pending. This step performed no database reset or guest credential issuance.
- The operator signed in on desktop, but desktop Chrome access was denied and the in-app dashboard still showed the sign-in page. A fresh production probe returned HTTP 200 for Render readiness and HTTP 404 for both the new backend ticket endpoint and the Vercel guest gateway. The phone retest is waiting for the production cutover.
- After explicit approval to update `main`, fast-forwarded `origin/main` from `c9d23e4` to the exact `634cffc` candidate through Git. A read-only snapshot verified Alembic `0015`, 131 reservations, both protected reservations, six active stays, and four active stays at or before their departure date. No credential was issued during the deployment handoff.
- GitHub Actions passed and both providers reported success for `634cffc`. On December 19, 2026 at 13:11 UTC, Render readiness returned HTTP 200 with PostgreSQL and Redis healthy. Production Vercel served the new guest route with `Cache-Control: no-store`. Both guest authentication endpoints returned HTTP 401 without a session. Vercel blocked a foreign-origin exchange with HTTP 403 and rejected an invalid code on the approved origin with HTTP 401. The live room-203 context returned HTTP 200, and the anonymous WebSocket upgrade returned HTTP 403. [CI](https://github.com/26rao/stayOS/actions/runs/50491161167) · [Render deployment](https://dashboard.render.com/web/srv-dcgd04i9lscs73cdabpg/deploys/dep-dcj83coae00c73a5ub90) · [Vercel deployment](https://vercel.com/nehas-projects-c2f830a6/stay-os/5zJJKsUr81BCSJSfLqxYNJaZjREB)
- The post-deployment read-only check again found Alembic `0015`, 131 reservations, both protected reservations and zero guest credential rows. The release is ready for the physical test. A fresh code from reception must be exchanged on the phone before testing refresh and the authenticated **Live updates** indicator.

### Final functional corrections candidate · 2026-12-20

- Production commit `634cffc` remains deployed. The read-only inspection of The Banyan Courtyard in `stayos-dev` again found zero guest credential rows. The reported physical-phone rejection could not be matched to a stored credential, and its exact cause remains unconfirmed. Confirmed a separate reception defect: a committed reissue revokes the previous code, and a lost response could leave the previous code displayed. The revised panel clears it when reissue begins, blocks duplicate in-flight issuance for that stay, and asks reception to issue a fresh code after a failed response. The room QR endpoint only reads room data. Added request-correlated issuance and rejection logs, a guest support reference, and a check that the same-origin gateway receives both session cookies before returning success. Existing single-use, cookie, expiration, CSRF, and tenant controls remain enforced.
- Booking now shows equivalent category offers once and sorts them by nightly price. The count covers the searched nights. Distinct rates, capacities, or amenities stay separate. Quantity and combination review show proposed room numbers, guest allocations, extra beds, and available rate details. In isolated PostgreSQL, two Suite rooms at ₹7,250 per room per night returned a ₹29,000 two-night total, confirmed rooms 205 and 206, and replayed the same group with the original idempotency key. The demo imagery retains the fictional-property disclosure.
- The public QR FAQ uses the actual guest access workflow, links to the guest access page, and makes zero model and tool calls. Simple policy questions use hybrid RAG, complete structured availability questions use the existing booking tool, and complex requests use LangGraph. The assistant carries up to four previous user turns and revalidates the selected published quote before preparing a pending booking. Real Groq completed the four-turn extra-bed scenario, quoted ₹12,600, and waited for explicit confirmation. Real FastEmbed and hybrid retrieval returned a cited answer from an isolated breakfast policy. The hosted knowledge base was left in place because the operator will add the policy text through the site.
- **Timing samples** (milliseconds, December 20). Production `634cffc` QR FAQ took 2,749 and 3,244 end to end over warm HTTP, with 1,376 and 1,432 reported for the assistant and one policy tool per turn. Both abstained. Chromium mobile emulation against production took 5,081 ms and also abstained. Isolated candidate QR FAQ took 872 and 905 ms over warm HTTP (583–617 ms combined database execution), and 1,123 ms in the candidate browser. First request in the local process took 2,436 ms. It does not measure a Render cold start. The measured initial Render readiness probe took 3,340 ms, and the provider did not identify it as a cold start. Current candidate stage timings are inclusive and can overlap. Environments differ, so these numbers do not establish a production speedup.

| Isolated warm candidate | Client total | API total | Database | Embed | Retrieval | Groq HTTP / provider completion | LLM / tools |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Breakfast policy | 3,095 | 3,039 | 1,321 | 170 | 589 | 1,042 / 93 | 1 / 1 |
| Structured availability | 1,530 | 1,433 | 903 | — | — | — | 0 / 1 |
| Four-turn Groq booking, per turn | 2,162–2,759 | 2,029–2,734 | 1,062–1,547 | — | — | 445–665 / 128–228 | 1 / 1 |

- Sixteen targeted backend checks passed in the isolated test database. The updated QR and booking confirmation tests both passed on rerun, and the request-reference logging regression passed. The frontend production build and TypeScript check passed. Eight Playwright fixture tests passed on the first run and the category test passed on rerun after correcting its selector. The repository secret scan and the same scan rules applied to the new source files found zero matches. Separately, actual Next.js and FastAPI with isolated PostgreSQL in Chromium iPhone emulation verified HTTP 200 on first guest exchange, the HttpOnly session and CSRF cookies, refresh persistence, HTTP 401 on reuse, HTTP 403 without CSRF, and HTTP 201 for a towel request that appeared in history. The backend suite covered checkout revocation. The isolated browser used no Redis and did not verify authenticated WebSockets or staff-side event delivery.
- No hosted reservation, credential, seed, policy, or checkout mutation was made. Public assistant probes wrote ordinary assistant traces. The temporary isolated browser fixture schema and code file were removed. Hosted signed-in QR, refresh, live updates, and checkout still require a fresh reception code on the deployed candidate. No merge or deployment was performed.
- **Tradeoff.** A lost response can leave a one-time code consumed. Reception reissue restores access without making the code reusable, and request references preserve evidence for diagnosing the failed attempt. Why must a selected quote be revalidated before confirmation? What can an HTTP server know about whether a browser accepted its authentication cookies?

### Guest onboarding and owner session release · 2026-12-20

- Guest access recognizes the known booking-reference formats before submitting an exchange. Reception separates the booking reference, physical room, room-only QR, portal link, and copyable one-time code. The panel shows expiration and hides expired codes. The prior stale-display fix remains in place.
- The staff client previously discarded the Supabase refresh token. It now retains the rotating pair in tab-scoped session storage and makes at most one refresh before retrying a protected API request. Generation checks prevent an in-flight refresh from restoring a signed-out session or replaying an old upload as a different user. The owner Knowledge page distinguishes an index fetch failure from an empty index and gives upload or query errors their own message. Backend membership and document upload authorization are unchanged. No new migrations. Hosted Alembic and the candidate head are both `0015`.
- The hosted tenant has an indexed version 1 of `Banyan_Courtyard_Hotel_Policies.pdf`, with two pages, two chunks, and the real `fastembed/all-MiniLM-L6-v2-384` model. A hosted breakfast answer cited both that PDF and the dining guide, and returned both opening times. The PDF also conflicts with the dining guide on room-service closing time. Public checkout and cancellation responses cited existing documents. The operator approved retaining breakfast from 7:30 to 10:30 AM and room service from 7:00 AM to 10:30 PM IST. The indexed PDF is still active pending a verified replacement.
- The release preflight returned Vercel HTTP 200, Render readiness HTTP 200 with PostgreSQL and Redis healthy, and exact Vercel origin on the API Authorization preflight. The anonymous profile API returned HTTP 401. All four QStash schedules retained their expected destinations. Provider logs showed recent HTTP 200 callbacks for outbox and overdue tasks.
- **Reset preflight.** The verified `stayos-dev` Banyan tenant had 133 reservations, 93 guests, 90 stays, 106 orders, 50 service requests, 90 invoices, 85 payments, 40 feedback records, 69 notifications, 13 knowledge versions, 19 chunks, and 11 membership rows. Both `STY-EAD09EA8` and `STY-E2DCD68F` remain protected. The legacy reset helper removes the hotel and its memberships, so it cannot satisfy the preservation requirements. This preflight ran in a read-only transaction. Backup validation, the exact dependency-scoped delete and recreation counts, and an isolated rehearsal are required before a proposed reset can be approved.
- **Tradeoff.** Tab-scoped staff sessions keep refresh state isolated across independently opened role windows. Why should only one request rotate the token when multiple requests see a 401? Where should an application validate an authorization token before deciding whether an upload is safe to retry?

#### Hosted release results

- Fast-forwarded `main` to `5f1d9bc`. GitHub Actions passed both jobs. Vercel and Render reported successful deployments for that exact commit. Post-deploy readiness returned HTTP 200 with PostgreSQL, pgvector, btree_gist, and Redis healthy. CORS allowed the Vercel Authorization preflight and rejected a foreign origin. The guest gateway returned HTTP 401 with `Cache-Control: no-store` without a stay session. Four targeted local Playwright checks, production build, TypeScript, and the staged secret scan passed. [GitHub Actions](https://github.com/26rao/stayOS/actions/runs/50588463217) · [Vercel](https://vercel.com/nehas-projects-c2f830a6/stay-os/EGswXANxApX1aNCvY7YcgHAeXCYP) · [Render](https://dashboard.render.com/web/srv-dcgd04i9lscs73cdabpg/deploys/dep-dcjms5dbedkc73bcdnkg)
- Actual hosted mobile Chromium showed three category cards for five rooms available across the full December 21–23 stay, sorted at ₹3,500, ₹5,500, and ₹7,250 per night. Choosing two Standard rooms showed proposed rooms 105 and 106, one guest each, and ₹14,000 total. Hosted desktop Chromium showed the cross-year ₹14,000 group and ₹12,600 Deluxe extra-bed offers, a December 27 split transfer, and a duration-preserving flexible option. The deployed guest form recognized a booking reference before issuing any exchange request. [Quantity review](docs/screenshots/live-qa/booking-category-quantity-release.png) · [Guest guidance](docs/screenshots/live-qa/guest-booking-reference-release.png)
- Real hosted Groq took 2.01–3.41 seconds per turn across a four-turn extra-bed conversation and prepared the same ₹12,600 option for confirmation. That conversation was left unconfirmed. A separate explicitly approved test used the live assistant to prepare and confirm one ₹5,500 Deluxe stay, `STY-96F373DF`, room 203, December 20–21. A replay returned the same booking reference. Read-only inspection verified the room was ready and had no active stay at 11:31 IST. Both protected reservations remain. Hosted departure, credential issuance, and guest-service mutations are pending staff sign-in.
- Warm hosted QR answers took 1,117 and 1,340 ms over HTTP, with 505–533 ms in the API and no model or tool calls. Check-in policy took 13,325 ms on the first measured embedding request of the deployment, including 11,194 ms embedding, and 2,471 ms on repeat with 208 ms embedding. The initial readiness probe took 3,669 ms and did not establish a Render cold start. Hosted checkout, cancellation, extra-bed, and housekeeping questions returned cited answers. The existing dining hours were confirmed by the operator. The [replacement policy](docs/banyan-courtyard-policy.md) is prepared for owner ingestion under the PDF's existing title. The indexed PDF has not yet been superseded.
- Reset dry run after the approved booking found 134 reservations. Exactly 120 match the premium seed marker, with 80 associated guests, 90 stays, 106 orders, 50 service requests, 90 invoices, and 40 feedback rows. The 14 reservations outside that seed batch include both protected references and the new QA booking. All six named Auth profiles have matching hotel memberships. No deletion, backup capture, or reset rehearsal was performed. The legacy reset cannot be used for the required preservation scope.
- The local follow-up strips the legacy `(Demo)` suffix from the Banyan hotel name in booking, confirmation, guest access, guest folio, feedback, and staff screens. The local room illustrations, separate fictional-property disclosure, and **Record demo payment** label are retained. Production build, TypeScript, and four targeted Playwright checks passed for the follow-up. No backend or schema changed. Automatic approval review blocked a second update to `main` because the additional branding release needs explicit approval. The deployed version remains `5f1d9bc`.

### Room 204 release blocker · 2026-12-21

- Reproduced on `5f1d9bc` with reception and checked-in `STY-837DFD47`. The active stay and QR HTTP 200 were valid. The inline panel's bottom edge was 224 pixels above the viewport, so the button appeared to do nothing. Two new staff password logins and authenticated profile requests returned HTTP 200. The earlier Supabase 400 was not reproduced and did not cause the observed off-screen panel.
- The panel opens in a native modal on desktop and a bottom drawer on mobile, with focus restoration, separate retry guidance, and QR-only printing. Existing stay IDs, issuance and authorization are preserved. Five targeted Playwright and five isolated backend checks passed, as did TypeScript and the production build.
- Hosted reception issuance returned 201. The downloaded room-only SVG decoded with ZXing to the correct deployed HTTPS room URL. Both clipboard controls worked. Chromium mobile emulation exchanged a fresh code on its first attempt, refreshed as the same room 204 stay, and established an authenticated HTTP 101 WebSocket handshake. Replaced, used, expired, wrong-room and wrong-hotel codes returned 401. No credential value entered the evidence.
- Supabase real owner refresh and the verified profile returned HTTP 200. The uploaded PDF is active at v3, two pages and two compatible FastEmbed chunks. Real hybrid queries found conflicting dining hours, and the combined extra-bed-and-price query abstained. The other five tested topics returned grounded citations. No duplicate upload was made during this inspection.
- Used built-in image generation for Standard, Deluxe and Courtyard Suite interiors. Prompts requested lime plaster, dark teak, ivory linen, antique brass, soft morning light, and progressively larger rooms in one fictional Indian boutique hotel. The 1200×800 WebP assets replace the three existing `frontend/public/demo/banyan-{standard,deluxe,suite}.webp` files. The fictional-property disclosure and simulated payment label remain.
- **Tradeoff.** A native dialog keeps the controls in view even when the reservations list is scrolled. Its print view uses a separate room-only document. What can an HTTP 200 establish about a panel's placement on screen? Why must a replaced unused code fail even when its original expiry has not passed?
