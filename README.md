
<div align="center">

# StayOS

**Intelligent hospitality. Automated operations.**

Direct booking, guest services and day-to-day operations for independent hotels.

[![CI](https://github.com/26rao/stayOS/actions/workflows/ci.yml/badge.svg)](https://github.com/26rao/stayOS/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=next.js)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Agentic_AI-1C3C3C)

[Live demo](https://stay-os-eight.vercel.app/) ·
[API readiness](https://stayos-api-p5sf.onrender.com/health/ready) ·
[Features](#features) ·
[Architecture](#architecture) ·
[Quick Start](#quick-start) ·
[Benchmarks](#benchmarks) ·
[Documentation](#documentation)

</div>

## Product Preview

The desktop landing and mobile booking screenshots were captured on live Vercel. Reception and dining show the deployed interface with synthetic API fixtures. The Banyan Courtyard is fictional and its property imagery is illustrative.

![StayOS public landing page on desktop](docs/screenshots/landing-desktop.png)

| Public Landing (Mobile) | Public Booking (Mobile) |
| :---: | :---: |
| ![StayOS landing page on mobile](docs/screenshots/landing-mobile.png) | ![StayOS booking portal on mobile](docs/screenshots/booking-mobile.png) |

| Reception Timeline | Guest Dining (Mobile) |
| :---: | :---: |
| ![Room-by-room reception timeline with reservation bars and room readiness](docs/screenshots/reception-timeline.png) | ![Mobile guest dining menu and room service review](docs/screenshots/guest-dining-mobile.png) |

| Manager Hub (Tablet) | Owner Overview (Desktop) |
| :---: | :---: |
| ![StayOS manager operations hub on tablet](docs/screenshots/manager-hub-tablet.png) | ![StayOS owner executive overview on desktop](docs/screenshots/owner-overview-desktop.png) |

![StayOS checked-in guest portal on mobile](docs/screenshots/guest-portal-mobile.png)

## Overview

Guests can book directly, open a secure stay portal at check-in and request services. Front desk, kitchen, housekeeping and maintenance use role-scoped queues. Managers coordinate the shift, and owners can review revenue, room nights and response times.

The hosted demo is backed by synthetic records for The Banyan Courtyard, a fictional property with 12 rooms in three categories. The published walkthrough covers booking, the checked-in guest portal and six staff roles. [Demo walkthrough and account setup](docs/premium-demo.md)

Reservation recovery is deployed to Vercel and Render. Guests can compare multi-room stays, eligible extra beds, nearby dates, and itineraries with one room transfer. Four QStash schedules are active. [Release verification](PROGRESS.md#reservation-recovery-release)

The booking page groups equivalent rooms and shows proposed allocations before confirmation. Reception opens room access in a responsive dialog with a room QR and a separate one-time code. Hosted room 204 verification covered first-attempt exchange, refresh, authenticated staff and guest events, demo settlement, checkout, and session revocation. The physical iPhone check remains separate. [Live QA report](docs/live-qa-report.md#december-21-room-204-retest) · [Hosted reception drawer](docs/screenshots/live-qa/reception-guest-access-room204.png)

## Features

| Capability | Description |
| :--- | :--- |
| **Agentic AI** | LangGraph orchestration, multi-intent reasoning, and authorized tool execution |
| **Hybrid RAG** | Hotel-specific knowledge retrieval using pgvector, full-text search, and RRF |
| **Automation Agents** | Automated task allocation, reminders, escalations, and inventory alerts |
| **Reservations** | Availability recovery, atomic group booking, a room-by-room timeline, check-in eligibility, and printable confirmations |
| **Guest Experience** | Room QR and one-time access codes, AI concierge, room service review, request tracking, and printable folios |
| **Live Operations** | Real-time kitchen, housekeeping, and maintenance dashboards |
| **Billing & Inventory** | Consolidated invoices, atomic stock deductions, and sandbox payments |
| **Business Intelligence** | Occupancy, ADR, RevPAR, revenue, and operational analytics |

## Architecture

Vercel serves Next.js and the first-party guest HTTP gateway. Render runs FastAPI. Supabase provides staff authentication and PostgreSQL with pgvector. Upstash QStash sends signed scheduled jobs to Render. Redis delivers committed event notifications to authorized WebSocket clients. LangGraph uses Groq inference and FastEmbed-backed hybrid retrieval.

![StayOS hosted architecture with Vercel, Render, Supabase, Redis, QStash and Groq](docs/assets/architecture.svg)

### Engineering Highlights

- **Concurrency:** PostgreSQL GiST exclusion constraints and
  row-level locking prevent overlapping bookings and inventory overselling.
- **Reliability:** Transactional outbox, idempotent execution,
  bounded retries, and dead-letter handling.
- **Real-time systems:** Redis Pub/Sub and authenticated WebSockets
  with reconnect recovery.
- **Agentic AI:** Permission-scoped tools, structured outputs,
  execution budgets, and confirmation-bound mutations.
- **Security:** JWT authentication, RBAC, tenant isolation,
  secure guest sessions, CSRF protection, and audit logging.

[Explore the system design](docs/architecture_and_demo.md)

## Agentic Workflow

```mermaid
sequenceDiagram
    participant G as Guest
    participant A as AI Supervisor
    participant R as RAG
    participant T as Business Tools
    participant D as Database

    G->>A: Send towels and check breakfast timings
    A->>R: Retrieve hotel policy
    R-->>A: Grounded answer
    A->>T: Create housekeeping request
    T->>D: Validate and persist
    D-->>T: Request created
    T-->>A: Verified result
    A-->>G: Consolidated response
```

RAG retrieves static hotel knowledge. Authorized tools access
live availability, pricing, orders, and operational records.
Deterministic business services enforce all transactional rules.

## Benchmarks

| Metric | Recorded Result |
| :--- | ---: |
| Backend release baseline before the premium redesign | 48 passed |
| Premium browser tests with synthetic fixtures | 10 passed |
| Premium production routes built | 16 |
| Synthetic AI evaluation scenarios | 56 |
| Hybrid RAG Recall@5 | 100% |
| RAG groundedness | 97.06% |
| Agent tool selection accuracy | 100% |
| Verified agent task completion | 100% |
| Concurrent booking conflicts | 7 of 8 rejected |
| Backup and restore | Checksum verified |

### Agent Evaluation

| Metric | Single-Agent Baseline (Fake) | LangGraph (Fake) | Live Groq (`openai/gpt-oss-120b`, Held-Out) |
| :--- | ---: | ---: | ---: |
| Tool selection | 76.92% | 100% | 66.67% |
| Argument accuracy | 73.53% | 100% | 37.5% |
| Task completion | 83.87% | 100% | 60.0% |

Deterministic evaluation uses `fake` adapters (56 scenarios). Live held-out evaluation (26 scenarios) ran sequentially on Groq free tier (`openai/gpt-oss-120b`) + local CPU `sentence-transformers/all-MiniLM-L6-v2` (384-dim): `100%` Recall@5, `100%` answerability accuracy, `75%` groundedness, `57` requests, `34,111` total tokens, `0` HTTP `429` rate-limit errors, `$0.0` cost.

- [Deterministic evaluation report](docs/evaluation_report.md)
- [Live Groq held-out evaluation report](docs/live_groq_evaluation_report.md)

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL, pgvector, Alembic |
| AI | LangGraph, Hybrid RAG, Groq Cloud (`openai/gpt-oss-120b`/`20b`), FastEmbed (`all-MiniLM-L6-v2` ONNX) |
| Automation | Upstash QStash (hosted HTTP cron) or Celery + Beat (local), Redis |
| Real-time | WebSockets, Redis Pub/Sub |
| Infrastructure | Render, Vercel, Supabase, Upstash (Redis + QStash), Docker, GitHub Actions |
| Testing | Pytest, Playwright, Custom AI Evaluations |

## Quick Start

**Prerequisites:** Python 3.12+, Node.js 22+, PostgreSQL with
pgvector and btree_gist, Redis, and Supabase Auth configuration.

### 1. Clone and configure

```powershell
git clone https://github.com/26rao/stayOS.git
cd stayOS
Copy-Item .env.example .env
```

Configure `.env` with the required database, Redis, and
authentication settings.

Start local infrastructure or configure managed Supabase
and Upstash services.

```powershell
docker compose up -d
```

### 2. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# fastembed is included in requirements.txt (~205 MB RSS ONNX MiniLM embeddings)
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload
```

### 3. Automation

Choose **one** scheduler via `AUTOMATION_SCHEDULER` (never run both simultaneously):
- **Free hosted (`AUTOMATION_SCHEDULER=qstash`):** Signed Upstash QStash HTTP schedules invoke `/api/v1/internal/qstash/*` (see [Free Deployment Guide](docs/deployment.md)).
- **Local development (`AUTOMATION_SCHEDULER=celery`):** Run Celery Worker and Beat in separate terminals from `backend/`:

```powershell
celery -A app.workflows.celery_app worker --loglevel=info --pool=solo
```

```powershell
celery -A app.workflows.celery_app beat --loglevel=info
```

### 4. Frontend

From the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

| Service | URL |
| :--- | :--- |
| Application | http://localhost:3000 |
| API Documentation | http://localhost:8000/docs |
| Health Check | http://localhost:8000/health |
| Readiness | http://localhost:8000/health/ready |

[Complete setup and demo walkthrough](docs/architecture_and_demo.md)

## Testing

Run backend tests against a separate test database.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

```powershell
cd frontend
npm run typecheck
npm run build
npx playwright test
```

- **Mocked browser verification.** The premium production build passed all 10 Playwright tests, including role routing, booking retries, and the guest journey with synthetic fixtures.
- **Hosted verification.** Render health, PostgreSQL and Redis readiness, credentialed CORS, public availability, booking retries, six role memberships and the seed replay were checked. The signed-in staff and guest walkthrough uses operator-held passwords and a fresh guest QR credential.
- **Live model verification.** The public booking assistant used Groq `openai/gpt-oss-120b` and the hosted policy index to answer a breakfast question with a citation. The local evaluation and this hosted smoke cover different environments. [Release evidence and limits](PROGRESS.md)

The free Render service can cold start. Signed-in staff workflows, mobile QR exchange, paid-action confirmation and authenticated WebSocket updates still need a hosted walkthrough. The seeded payments are demo records. [Signed-in verification steps](docs/premium-demo.md#signed-in-live-walkthrough)

## Repository Structure

```text
stayOS/
├── backend/       # APIs, domain services, agents, RAG
├── frontend/      # Guest, staff, and owner portals
├── evaluations/   # AI benchmarks and regression datasets
├── docs/          # Technical documentation
├── .github/       # CI/CD workflows
├── compose.yaml   # Local infrastructure
└── render.yaml    # Deployment configuration
```

## Documentation

- [Architecture & Demo](docs/architecture_and_demo.md)
- [AI Evaluation Report (Deterministic)](docs/evaluation_report.md)
- [AI Evaluation Report (Live Groq Held-Out)](docs/live_groq_evaluation_report.md)
- [Implementation Specification](IMPLEMENTATION_PLAN.md)
- [Engineering Progress](PROGRESS.md)
- [Free Portfolio Deployment Guide](docs/deployment.md)
- [Premium Demo Seed and Account Setup](docs/premium-demo.md)
- [Deployment Blueprint (Render Free)](render.yaml)
- [Deployment Blueprint (Paid Workers)](render.production.yaml)

## Roadmap

- [x] Multi-tenant hotel management
- [x] QR-based guest services
- [x] Real-time operations and workflow automation
- [x] Agentic AI and hybrid RAG
- [x] Billing, inventory, and business intelligence
- [x] Automated testing and deterministic AI evaluation
- [x] Live LLM benchmarking (Groq Cloud + CPU `all-MiniLM-L6-v2`)
- [x] Public deployment (Vercel Hobby + Render Free + Supabase + Upstash)
- [ ] Commercial pilot validation

## License

All rights reserved. No open-source license has been established.
