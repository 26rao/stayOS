# StayOS

Multi-tenant hotel operations and AI concierge platform for independent 10–30 room properties, built as a modular monolith with FastAPI, Next.js, PostgreSQL (`pgvector` + `btree_gist`), Redis, Celery, and LangGraph.

[![StayOS CI](https://github.com/26rao/stayOS/actions/workflows/ci.yml/badge.svg)](https://github.com/26rao/stayOS/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=next.js&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20(pgvector%20%2B%20btree__gist)-336791?logo=postgresql&logoColor=white)

**Development status:** Feature implementation for MVP milestones `T01`–`T16` is complete and verified in CI and against managed cloud infrastructure (Supabase PostgreSQL + Upstash Redis). Hosted PaaS deployment (`render.yaml` and Vercel) is configured in repository manifests; no public live demo URL is currently hosted.

---

## Overview

Independent boutique hotels typically coordinate room availability, front-desk check-in, housekeeping, room service, billing, and guest questions across disconnected spreadsheets and messaging tools. StayOS consolidates these workflows into four role-scoped web portals—public booking, mobile guest QR portal, department staff queues, and owner administration—sharing a single transactional source of truth.

The platform separates four distinct execution layers so probabilistic AI never compromises financial or operational invariants:

1. **Conventional synchronous business logic:** Room booking locks, stock deductions, state transitions, and invoice calculations execute inside ACID PostgreSQL transactions via FastAPI service functions.
2. **Event-driven automation:** Mutations atomically persist outbox records, which a Celery worker publishes to Redis Pub/Sub for live WebSocket UI refreshes and deduplicated notifications/escalations.
3. **Knowledge retrieval (RAG):** Static hotel policies (breakfast hours, Wi-Fi, checkout rules) are chunked, embedded into `pgvector`, and retrieved via hybrid keyword + vector Reciprocal Rank Fusion (RRF).
4. **Agentic AI:** A LangGraph supervisor classifies multi-intent requests, enforces actor-scoped tool allowlists, executes read-only/low-risk tools directly, and gates paid mutations behind explicit user confirmation.

---

## Product Demonstration

No screenshots or screen recordings are currently committed in the repository. A reproducible end-to-end walkthrough using the seeded 12-room fictional hotel (**The Banyan Courtyard (Demo)**, `banyan-courtyard-demo`) is documented in [docs/architecture_and_demo.md](docs/architecture_and_demo.md).

Summary of the runnable local demo journey:
- **Public booking:** Search availability for dates on `/booking/banyan-courtyard-demo` and book Room `203` with server-calculated `nightly_rate_snapshot`.
- **Check-in and QR guest portal:** Check in Room `203` from `/staff/reservations`, issue an expiring single-use stay credential, open the QR URL (`/guest/access?hotel=banyan-courtyard-demo&room=203`), and unlock `/guest` with `HttpOnly` session cookies and CSRF protection.
- **AI concierge and live staff sync:** Submit a multi-intent guest message asking for breakfast hours, requesting towels, and ordering a menu item; confirm the pending paid order in the UI and observe real-time WebSocket updates on `/staff/kitchen` and `/staff/tasks`.
- **Checkout and owner visibility:** Complete fulfillment, finalize and pay the invoice on `/staff/billing/[stayId]`, check out (atomically revoking guest sessions and queueing room cleaning), and inspect SQL KPIs on `/owner/analytics`.

---

## Capabilities

| Domain | Implemented | Sandbox / Configurable | Not Implemented / Deferred |
| --- | --- | --- | --- |
| **Reservations & Guest** | Availability search, exclusion-constrained bookings, check-in/out, static room QR + expiring guest credential exchange, feedback tokens | Email adapter (`dev`/in-app notification log) | OTA channel sync (Booking/Airbnb), real ID/KYC verification, live WhatsApp integration |
| **Hotel Operations** | Role-scoped department queues (`kitchen`, `housekeeping`, `maintenance`), deterministic least-load task assignment, manual assign/transition | — | External SMS/push paging |
| **Workflow Automation** | Transactional outbox polling, bounded retry with backoff, dead-letter status, Celery Beat jobs (overdue tasks, low stock, arrival reminders) | Redis TLS (`rediss://`) and standalone worker topology | Multi-region failover workers |
| **AI & RAG** | PDF/TXT/MD ingestion (`5 MiB` cap), versioning, hybrid keyword + `pgvector` RRF retrieval, LangGraph multi-intent concierge with 9 Pydantic-validated tools | `fake` deterministic adapter (default) or OpenAI-compatible LLM/embedding provider (`RAG_PROVIDER` + `RAG_API_KEY`) | Fine-tuning, multi-modal documents, external URL scraping |
| **Billing & Inventory** | Menu recipes, ordered stock locking (`FOR UPDATE`), invoice aggregation without double counting, manual settlement, idempotent Razorpay test order + signed webhook handler | Razorpay HMAC webhook signature verification (`RAZORPAY_WEBHOOK_SECRET`) | Live payment capture, GST/tax configuration, automated refunds |
| **Business Intelligence** | SQL KPI aggregations (Occupancy, ADR, RevPAR, average rating, task completion times, low-stock count) and audit log query | — | Custom BI report builder |

---

## System Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Portals (Next.js App Router)"]
        Pub["Public Booking (/booking/[slug])"]
        Guest["Mobile Guest & AI Concierge (/guest)"]
        Staff["Staff Queues (/staff/*)"]
        Owner["Owner Console (/owner/*)"]
    end

    subgraph Edge["API & Security Boundary (FastAPI)"]
        MW["Security Middleware<br/>(Rate Limits, 6 MiB Cap, CSRF, CORS, Redacted Logs, Request ID)"]
        Auth["Auth Dependencies<br/>(Supabase JWKS JWT / Guest Cookie & Bearer Hash)"]
        Routers["REST + WebSocket Routers (/api/v1)"]
    end

    subgraph Domain["Modular Monolith Core"]
        Services["Domain Services<br/>(hotels, reservations, stays, orders, operations, billing, inventory, analytics)"]
        Agent["LangGraph Supervisor<br/>(9 Strict Tools, 8-Call Budget, Confirmation Binding)"]
        RAG["Hybrid RAG Pipeline<br/>(PDF/Text Chunker, Embeddings, RRF Search)"]
    end

    subgraph DataAsync["Transactional Data & Async Workers"]
        PG[("PostgreSQL 17<br/>(pgvector + btree_gist + Outbox)")]
        Redis[("Redis<br/>(Broker, Rate Limits, Pub/Sub)")]
        Worker["Celery Worker & Beat<br/>(Outbox Publisher, Escalations, Alerts)"]
    end

    subgraph External["Optional External Providers"]
        Supa["Supabase Auth (JWKS)"]
        LLM["OpenAI-Compatible LLM / Embeddings"]
        Rzp["Razorpay Webhook (HMAC)"]
    end

    Clients -->|HTTPS / WSS| MW
    MW --> Auth --> Routers
    Routers --> Services
    Routers --> Agent
    Routers --> RAG
    Agent -->|Authorized Calls Only| Services
    Agent --> RAG
    Services --> PG
    RAG --> PG
    Worker <-->|Poll Outbox / Dedupe| PG
    Worker <-->|Tasks / PubSub| Redis
    MW <-->|Counters| Redis
    Routers <-->|WS Subscribe| Redis
    Auth -.->|JWKS Verification| Supa
    Agent -.->|Optional Live Mode| LLM
    RAG -.->|Optional Live Embeddings| LLM
    Rzp -.->|Signed Webhook| Routers
```

### Request Lifecycle & Component Responsibilities

- **Security and middleware (`backend/app/core/security.py`):** Every request receives an `X-Request-ID`, passes payload-size (`6 MiB`) and sliding-window rate-limit checks (`public`, `auth`, `ai` buckets backed by Redis with in-memory fallback), undergoes double-submit CSRF + `Origin` checks on cookie-authenticated mutations, and writes PII-redacted JSON access logs.
- **Authorization (`backend/app/modules/auth/`, `stays/`):** Staff routes verify Supabase JWT signatures against configured JWKS (`RS256`/asymmetric) or explicitly configured secret, then load an active `Membership` row for `(hotel_id, auth_user_id)`. Guest routes resolve an opaque SHA-256 hashed session token from `HttpOnly` cookie or `Bearer` header linked to an active non-checked-out stay.
- **Domain services (`backend/app/modules/`):** Route handlers stay thin; invariants, state transitions, stock locks, and outbox inserts execute atomically inside synchronous SQLAlchemy 2 sessions.
- **Real-time synchronization (`backend/app/modules/realtime/`):** State mutations write minimal `{event_id, type, entity_id, version, occurred_at}` payloads to `outbox_events` in the same DB transaction. After commit, Celery publishes to Redis Pub/Sub channels (`hotel:{id}`, `stay:{id}`). Connected WebSocket clients refetch authorized REST endpoints rather than trusting event payloads for state.

---

## Engineering Decisions and Trade-Offs

| Decision | Rationale | Benefit | Limitation |
| --- | --- | --- | --- |
| **Modular monolith over microservices** | Domain boundaries share transactions (e.g., checkout revokes sessions, marks room dirty, and creates cleaning tasks). | Strong ACID consistency, single deployable API image, simple local onboarding. | API modules scale together; high-throughput modules would need extraction later. |
| **PostgreSQL `btree_gist` exclusion constraint** | Application-level date checks fail under concurrent booking requests. | Database rejects overlapping `confirmed`/`checked_in` `[)` date ranges atomically with `409` under concurrency. | Coupled to PostgreSQL `daterange` + `btree_gist` extension. |
| **Sorted `SELECT ... FOR UPDATE` for stock** | Concurrent kitchen orders competing for shared recipe ingredients can oversell or deadlock. | Deterministic lock ordering by `inventory_item_id` prevents negative stock and avoids lock-order deadlocks. | Serializes concurrent orders sharing the same ingredient row. |
| **Transactional outbox + Redis Pub/Sub + REST refetch** | Publishing to Redis before DB commit drops or leaks uncommitted state; pushing full records risks stale/unauthorized caches. | Zero PII on WebSockets, guaranteed commit-before-publish, automatic catch-up on reconnect. | Polling interval adds minor propagation latency when `OUTBOX_INLINE_PUBLISH=false`. |
| **Tools for live data, RAG for static policies** | Vector chunks can go stale and cannot safely answer room availability, menu pricing, or order state. | Live queries and mutations call audited service functions; RAG explicitly abstains on live price/availability queries. | Requires maintaining typed tool schemas alongside new business capabilities. |
| **Confirmation binding on paid AI actions** | LLMs can misinterpret ambiguous orders or bookings. | `prepare_*` stages a payload hash and returns a `pending_actions` item; `confirm_*` re-validates hash and executes idempotently. | Adds one extra confirmation turn for guests before order/booking creation. |
| **Fixed-minute Redis counters + local fallback** | Keeps request latency low without multi-key Lua sorted sets and avoids failing open on transient Redis blips. | Simple atomic `INCR`/`EXPIRE` behavior with graceful degradation. | Allows up to ~2x boundary burst across minute boundaries and per-process counts if Redis drops. |

---

## AI System Design

The concierge is implemented as an explicit LangGraph state machine (`backend/app/agents/graph.py`) separate from deterministic Celery workflows:

- **Supervisor & actor scoping:** Guest endpoints allow only `GUEST_ALLOWED_TOOLS` (`search_policy`, `get_menu`, `get_order_status`, `create_service_request`, `prepare_food_order`, `confirm_food_order`). Public booking endpoints allow only `PUBLIC_BOOKING_ALLOWED_TOOLS` (`search_policy`, `check_availability`, `prepare_reservation`, `confirm_reservation`). Neither scope exposes `hotel_id` or `stay_id` to model control; both are injected from verified auth context.
- **Strict schemas, budgets, and failure handling:** Every tool argument model inherits `ConfigDict(extra="forbid")`. Runs enforce a maximum of `8` tool calls (`AGENT_MAX_TOOL_CALLS`) and a deadline (`AGENT_TIMEOUT_SECONDS=15.0`). Multi-intent requests iterate step-by-step and return truthful partial success if one tool fails while earlier actions committed.
- **RAG ingestion & retrieval (`backend/app/rag/`):** Uploads accept `.pdf`, `.txt`, and `.md` up to `5 MiB`, supersede prior active versions per title, chunk at ~`400` tokens with `60`-token overlap preserving page numbers, store `384`-dimensional vectors (`pgvector` cosine distance), and fuse vector + keyword rankings with RRF (`k=60`). Deleted or superseded documents are excluded by query filters.
- **Prompt injection & untrusted text mitigation:** Known injection instructions (`ignore previous instructions`, credential/system prompt exfiltration, SQL injection patterns) are refused cleanly at supervisor entry, retrieved document sentences matching injection patterns are stripped prior to response synthesis, and no dynamic SQL or shell tools exist.
- **Observability:** Every execution persists an `agent_runs` record (model, latency, token counts, redacted user message, execution trace) and per-step `agent_actions` idempotency records.

```mermaid
sequenceDiagram
    participant G as Guest Portal
    participant API as FastAPI + Security
    participant Sup as LangGraph Supervisor
    participant RAG as Hybrid RRF RAG
    participant Svc as Operations & Orders Services
    participant DB as PostgreSQL + Outbox

    G->>API: POST /api/v1/guest/assistant/messages (Cookie + X-CSRF-Token)
    API->>Sup: Verify Guest Stay Scope & Initialize State (budget=8)
    Sup->>Sup: Refuse injection / Parse multi-intent plan
    Sup->>RAG: search_policy("breakfast time")
    RAG->>DB: Hybrid keyword + pgvector cosine query (hotel_id scoped, status='ready')
    DB-->>RAG: Ranked chunks + page citations
    RAG-->>Sup: Grounded answer (or abstention)
    Sup->>Svc: create_service_request(category="towels")
    Svc->>DB: Commit request + staff_task + outbox_event
    Sup->>Svc: prepare_food_order(items)
    Svc->>DB: Record pending action + SHA-256 payload hash
    Sup-->>API: Reply + citation + pending_actions (awaiting confirm_action_id)
    API-->>G: 200 OK (Partial execution complete; Confirm button shown)
```

---

## Local Development

### Prerequisites

- **Python:** `3.12+` (CI runs Python `3.12` on Linux; local verification ran on Python `3.13.6`)
- **Node.js:** `22+` with `npm`
- **Database & Redis:** Either **Docker Desktop** (`compose.yaml`: `pgvector/pgvector:pg16` + `redis:7-alpine`) **or** managed **Supabase PostgreSQL** (`vector` + `btree_gist` extensions, Session Pooler port `5432`) and **Upstash Redis** (`rediss://` TLS).

### 1. Clone and Configure Environment

```powershell
git clone https://github.com/26rao/stayOS.git
cd stayOS
Copy-Item .env.example .env
```

Edit `.env` without committing credentials:
- **Docker Compose values:** `DATABASE_URL=postgresql+psycopg://stayos:stayos@localhost:5432/stayos`, `REDIS_URL=redis://localhost:6379/0`, and a distinct `TEST_DATABASE_URL` database (for example `stayos_test`).
- **Supabase / Upstash values:** Copy the Session Pooler URI (`:5432`, `sslmode=require`) to `DATABASE_URL` (plus a separate test project/DB in `TEST_DATABASE_URL`) and the Upstash `rediss://` URI to `REDIS_URL`.
- **Auth & AI:** Populate `SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` for login flows. Keep `RAG_PROVIDER=fake` and `AGENT_PROVIDER=fake` for offline/deterministic runs.

### 2. Start Infrastructure and Apply Migrations

If using local Docker Compose:

```powershell
docker compose up -d
```

Set up Python environment, verify dependencies/extensions, run migrations, and seed the demo property:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.seed
```

To also verify cloud database extensions and Redis Pub/Sub readiness:

```powershell
.\.venv\Scripts\python.exe scripts/verify_cloud_infra.py
```

To reset only the seeded fictional hotel (`banyan-courtyard-demo`), pass `--confirm-demo` (blocked whenever `APP_ENV=production`):

```powershell
.\.venv\Scripts\python.exe scripts/demo_reset.py --confirm-demo
```

### 3. Start Backend, Worker, Scheduler, and Frontend

Run each process in its own PowerShell terminal from the repository root:

```powershell
# Terminal 1: FastAPI API
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# Terminal 2: Celery worker (--pool=solo is recommended on Windows)
cd backend
.\.venv\Scripts\celery.exe -A app.workflows.celery_app worker --loglevel=info --pool=solo

# Terminal 3: Celery Beat scheduler
cd backend
.\.venv\Scripts\celery.exe -A app.workflows.celery_app beat --loglevel=info

# Terminal 4: Next.js frontend
cd frontend
npm ci
npm run dev
```

### Verification Endpoints & Demo Access

- **Frontend:** `http://localhost:3000`
- **Swagger / OpenAPI docs:** `http://localhost:8000/docs`
- **Liveness:** `http://localhost:8000/health` (`{"status":"ok"}`)
- **Readiness (Postgres, extensions, Redis):** `http://localhost:8000/health/ready`
- **Staff login note:** To log in to `/login` against your own Supabase Auth project, pass your Supabase user UUID when seeding: `python -m app.db.seed --owner-user-id <SUPABASE_AUTH_USER_UUID>`.

---

## Testing and Reliability

The test suite spans unit checks, Alembic migration round-trips, real PostgreSQL transaction isolation tests, Redis/WebSocket sync, AI guardrails, hardening checks, and Playwright browser flows.

### Commands

```powershell
# Secret scan across git-tracked files (repo root)
.\backend\.venv\Scripts\python.exe backend\scripts\secret_scan.py

# Complete backend suite (requires distinct TEST_DATABASE_URL and REDIS_URL)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Standalone resilience drills (against TEST_DATABASE_URL)
.\.venv\Scripts\python.exe scripts/backup_restore_drill.py
.\.venv\Scripts\python.exe scripts/load_test.py

# Frontend typecheck, production build, and Playwright E2E (mocked API routes)
cd ..\frontend
npm run typecheck
npm run build
npx playwright test
```

### Observed Verification Results

- **Backend suite (`pytest -v`):** **`37 passed`** across 16 test files (`tests/test_health.py` through `tests/test_deploy_t16.py`) on Python `3.13.6` against live Supabase PostgreSQL 17.12 and Upstash Redis, and passing in GitHub Actions CI ([Run `49211941062`](https://github.com/26rao/stayOS/actions/runs/49211941062)) on Python `3.12` + `pgvector:pg17` + `redis:7-alpine`.
- **Backup/restore drill (`scripts/backup_restore_drill.py`):** Verified logical snapshot, truncate, dependency-ordered restore, row count parity (`9` tables, `8` rows, `2714` bytes), and SHA-256 checksum match (`checksum_match=true`, `11057.02 ms`).
- **Concurrency/load drill (`scripts/load_test.py`, `concurrency=8`, `30` requests against cloud test DB):** `0` server `5xx` errors, `1` winner and `7` `409` conflicts on concurrent identical room bookings, `3` orders placed and `5` `409` stock rejections when `3` inventory units were contested (`remaining_stock=0.0`), `p50=2663.62 ms`, `p95=5321.32 ms` (includes remote WAN RTT to cloud test DB).
- **Frontend & Playwright E2E:** `tsc --noEmit` (`0` errors), `next build` (`15/15` routes), and `tests/core-journey.spec.ts` (`1 passed` using mocked API/Supabase responses). **Note:** Frontend CI/Playwright tests verify UI behavior with route mocks rather than live backend network calls, and Vitest unit tests are not currently present in `frontend/`.

---

## AI Evaluation

Offline deterministic evaluation lives in `evaluations/` (`56` synthetic scenarios split into `30` dev and `26` held-out cases across retrieval, answerability, tool selection, exact arguments, multi-intent, permission enforcement, and failure handling). Paid live-LLM evaluation requires setting `RAG_PROVIDER` + `RAG_API_KEY` and explicit opt-in (`--paid`).

Reproduce the deterministic benchmark report (executed automatically in `backend/tests/test_eval_t14.py`):

```powershell
cd backend
.\.venv\Scripts\python.exe ..\evaluations\runner\run_eval.py
```

Recorded results from [docs/evaluation_report.md](docs/evaluation_report.md) using the deterministic adapters (`fake-hash-rag-v1-384`, `fake-langgraph-supervisor-v1`, `$0.0` API cost):

| Metric / Mode | Cases | Recall@5 | Answerability / Tool Acc | Groundedness / Exact Arg Acc | Verified DB Completion | Unauth Rejection |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `keyword_only` RAG | 17 | 1.0 | 1.0 | 0.9706 | — | — |
| `vector_only` RAG | 17 | 1.0 | 0.9412 | 0.9118 | — | — |
| `hybrid_rrf` RAG | 17 | 1.0 | 1.0 | 0.9706 | — | — |
| `single_agent_baseline` | 39 | — | 0.7692 | 0.7353 | 0.8387 | 1.0 |
| `langgraph_routed` | 39 | — | 1.0 | 1.0 | 1.0 | 1.0 |

Because CI runs with deterministic `fake` adapters, these numbers verify routing, retrieval logic, schema validation, and DB persistence invariants—not live foundation model accuracy or real token pricing.

---

## Security and Privacy

### Implemented Controls
- **Authentication & RBAC:** Asymmetric Supabase JWKS JWT validation rejects missing, expired, wrong-issuer/audience, `alg=none`, and HS256-confused tokens (`app/modules/auth/jwt.py`). Endpoints enforce active `Membership.role` checks (`owner`, `reception`, `kitchen`, `housekeeping`, `maintenance`).
- **Tenant Isolation:** Tenant-owned tables include `hotel_id` and composite foreign keys (`UNIQUE (id, hotel_id)`) enforced at the PostgreSQL constraint layer, verified by cross-tenant tests.
- **Guest Session Lifecycle & CSRF:** Expiring exchange credentials are stored SHA-256 hashed (`exchange_code_hash`), burned upon exchange, and swapped for opaque `HttpOnly`, `SameSite=lax` session cookies (marked `Secure` when `APP_ENV=production`) paired with double-submit `stayos_csrf_token` / `X-CSRF-Token` and `Origin` checks (`app/core/security.py`).
- **Input & Payload Guards:** Pydantic validation, generic login error messages (`Invalid email or password.`), strict CORS allowlist (removing `"*"`), `6 MiB` request body limits, `5 MiB` document upload caps (`PDF`/text magic-byte & extension checks), and HMAC SHA-256 Razorpay webhook verification with provider event ID deduplication.
- **Observability & Secrets Hygiene:** Structured JSON access logs and agent traces scrub credentials, bearer tokens, emails, and phones (`app/core/logging.py`), `scripts/secret_scan.py` runs in CI, and `scripts/demo_reset.py` aborts when `APP_ENV=production`.

### Security Limitations
- No external penetration test or formal compliance audit (GDPR, PCI, DPDP) has been performed.
- No distributed multi-node token revocation cache exists beyond database checks on guest session `revoked_at` and stay checkout timestamps.
- Commercial pilot deployment requires legal review, property tax configuration, and live secret provisioning.

---

## Repository Structure

```text
stayOS/
├── .github/workflows/ci.yml      # GitHub Actions CI (secret scan, pytest, typecheck, build, Playwright)
├── compose.yaml                  # Optional local PostgreSQL (pgvector) and Redis containers
├── render.yaml                   # Managed API, Celery worker, and Celery Beat deployment blueprint
├── .env.example                  # Documented environment variable template
├── backend/
│   ├── Dockerfile                # Non-root Python 3.12 API container
│   ├── alembic/                  # Migrations (0001–0012)
│   ├── app/
│   │   ├── main.py               # FastAPI entrypoint, middleware registration, /health probes
│   │   ├── core/                 # Config normalization, DB/Redis connectors, logging, security, errors
│   │   ├── db/                   # SQLAlchemy base/session and idempotent demo seed (seed.py)
│   │   ├── modules/              # Domain modules (auth, hotels, reservations, stays, orders,
│   │   │                         #   operations, realtime, automation, billing, inventory, analytics)
│   │   ├── rag/                  # Document parser, chunker, pgvector + RRF retrieval
│   │   ├── agents/               # LangGraph supervisor, Pydantic tool schemas, tool executor
│   │   └── workflows/            # Celery app & Beat tasks (outbox, escalation, low stock, reminders)
│   ├── scripts/                  # verify_cloud_infra.py, secret_scan.py, backup_restore_drill.py,
│   │                             #   load_test.py, demo_reset.py
│   └── tests/                    # 37 backend tests covering T01–T16 and regression cases
├── frontend/
│   ├── app/                      # Next.js App Router portals (booking, guest, staff, owner, login)
│   ├── lib/                      # Typed API client, CSRF header injection, generic auth error mapping
│   └── tests/core-journey.spec.ts# Playwright E2E journey test (mocked API layer)
├── evaluations/                  # Synthetic dev/held-out evaluation scenarios and runner
└── docs/                         # architecture_and_demo.md and evaluation_report.md
```

---

## Known Limitations and Roadmap

- **Current baseline:** All `T01`–`T16` MVP milestones are implemented and tested locally and in CI.
- **External deployment pending:** Live Render/Vercel hosting must be connected manually to your own PaaS accounts; Render starter instances may also incur cold starts unless upgraded.
- **Deferred integrations:** OTA channel sync (Booking.com/Airbnb), live WhatsApp Business messaging, property-specific GST/invoice tax rules, live Razorpay refunds, and multi-property consolidated reporting are deferred post-MVP.
- **AI evaluation gap:** Live OpenAI-compatible foundation-model evaluation has not yet been executed or cost-benchmarked (`--paid` evaluation mode is opt-in only).

---

## Documentation and Licensing

- **Implementation specification:** [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)
- **Milestone and test log:** [PROGRESS.md](PROGRESS.md)
- **Five-minute demo and deployment runbook:** [docs/architecture_and_demo.md](docs/architecture_and_demo.md)
- **Latest AI evaluation output:** [docs/evaluation_report.md](docs/evaluation_report.md)
- **Deployment blueprint:** [render.yaml](render.yaml) and [.github/workflows/ci.yml](.github/workflows/ci.yml)

**Licensing:** No open-source license file has been added to this repository. All rights remain reserved unless an explicit license is established.
