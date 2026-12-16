
<div align="center">

# StayOS

**Intelligent hospitality. Automated operations.**

An agentic AI platform for hotel management, intelligent workflow
automation, and real-time guest experiences.

[![CI](https://github.com/26rao/stayOS/actions/workflows/ci.yml/badge.svg)](https://github.com/26rao/stayOS/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=next.js)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Agentic_AI-1C3C3C)

[Features](#features) ·
[Architecture](#architecture) ·
[Quick Start](#quick-start) ·
[Benchmarks](#benchmarks) ·
[Documentation](#documentation)

</div>

## Product Preview

Captured from Playwright verification across desktop (`1280×800`), tablet (`768×1024`), and mobile (`390×844`) viewports using mocked API responses:

| Public Landing (Mobile) | Public Booking (Mobile) |
| :---: | :---: |
| ![StayOS landing page on mobile](docs/screenshots/landing-mobile.png) | ![StayOS booking portal on mobile](docs/screenshots/booking-mobile.png) |

| Manager Hub (Tablet) | Owner Overview (Desktop) |
| :---: | :---: |
| ![StayOS manager operations hub on tablet](docs/screenshots/manager-hub-tablet.png) | ![StayOS owner executive overview on desktop](docs/screenshots/owner-overview-desktop.png) |

## Overview

StayOS unifies hotel reservations, guest services, staff operations,
billing, and business intelligence into a single multi-tenant platform.

Built for independent hotels, it combines agentic AI, hybrid RAG,
and event-driven automation to reduce manual work while preserving
transactional integrity and operational control.

> **Project status:** Role-based UX redesign, backend API, and live
> demo deployment (`https://stay-os-eight.vercel.app` / `https://stayos-api-p5sf.onrender.com`)
> are verified; commercial pilot hardening remains ongoing.

## Features

| Capability | Description |
| :--- | :--- |
| **Agentic AI** | LangGraph orchestration, multi-intent reasoning, and authorized tool execution |
| **Hybrid RAG** | Hotel-specific knowledge retrieval using pgvector, full-text search, and RRF |
| **Automation Agents** | Automated task allocation, reminders, escalations, and inventory alerts |
| **Reservations** | Real-time availability, concurrency-safe bookings, check-in and checkout |
| **Guest Experience** | Secure QR access, AI concierge, room service, and request tracking |
| **Live Operations** | Real-time kitchen, housekeeping, and maintenance dashboards |
| **Billing & Inventory** | Consolidated invoices, atomic stock deductions, and sandbox payments |
| **Business Intelligence** | Occupancy, ADR, RevPAR, revenue, and operational analytics |

## Architecture

A modular monolith with asynchronous workers, transactional
business services, and an isolated AI execution layer.

```mermaid
flowchart LR
    UI["Next.js Portals"] --> API["FastAPI"]
    API --> Core["Domain Services"]
    API --> Agent["LangGraph"]

    Agent --> RAG["Hybrid RAG"]
    Agent -->|Validated Tools| Core
    Agent -.-> LLM["LLM Provider"]

    Core --> DB[("PostgreSQL")]
    RAG --> DB

    DB -->|Outbox| Worker["Celery / QStash"]
    Worker --> Redis[("Redis")]
    Redis --> WS["WebSockets"]
    WS --> UI
```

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
| Backend automated tests | 48 passed |
| Application routes built | 16 |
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

- **Mocked browser verification:** `npx playwright test` (`7 passed` across `core-journey.spec.ts`, `auth-and-roles.spec.ts`, and `roles-and-responsive.spec.ts`) runs against Next.js using mocked API routes to verify responsive layout, role gating, and UI workflows deterministically.
- **Live deployment verification:** Live connectivity, CORS preflight, database readiness, and public booking availability are verified directly against the deployed Render API (`https://stayos-api-p5sf.onrender.com`) and Vercel frontend (`https://stay-os-eight.vercel.app`), while live LLM + DB execution is verified via `backend/scripts/live_groq_smoke.py`.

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
