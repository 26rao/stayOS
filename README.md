
<div align="center">

# StayOS

**Intelligent hospitality. Autonomous operations.**

An agentic AI platform for hotel management, real-time guest services,
and intelligent workflow automation.

[![CI](https://github.com/26rao/stayOS/actions/workflows/ci.yml/badge.svg)](https://github.com/26rao/stayOS/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=next.js)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Agentic_AI-1C3C3C)

[Features](#features) ·
[Architecture](#architecture) ·
[AI System](#ai-system) ·
[Getting Started](#getting-started) ·
[Evaluation](#evaluation)

</div>

## Overview

StayOS unifies reservations, guest services, housekeeping, inventory,
billing, and business intelligence into a single multi-tenant platform
for independent hotels.

It combines deterministic business logic, event-driven automation,
retrieval-augmented generation (RAG), and agentic AI to automate
hotel operations without compromising transactional integrity.

> **Status:** MVP implemented and tested. Public deployment and
> live-model benchmarking remain pending.

## Features

| Module | Capabilities |
| :--- | :--- |
| Reservations | Real-time availability, conflict-safe bookings, digital check-in and checkout |
| Guest Experience | Secure room QR access, AI concierge, room service and live request tracking |
| Hotel Operations | Kitchen queues, housekeeping, maintenance and intelligent staff allocation |
| Automation | Scheduled reminders, task escalation, inventory alerts and event-driven notifications |
| Agentic AI | Multi-intent reasoning, hybrid RAG, authorized tool execution and confirmation workflows |
| Billing & Inventory | Consolidated invoices, atomic stock deductions and sandbox payment integration |
| Business Intelligence | Occupancy, ADR, RevPAR, revenue and operational performance analytics |

## Architecture

StayOS follows a **modular monolith** architecture with asynchronous
workers and event-driven communication.

```mermaid
flowchart TD
    Client["Next.js · Guest / Staff / Owner"] --> API["FastAPI"]

    API --> Auth["Authentication & RBAC"]
    Auth --> Core["Domain Services"]
    Auth --> Agent["LangGraph Supervisor"]

    Agent --> RAG["Hybrid RAG"]
    Agent --> Tools["Authorized Tools"]
    Tools --> Core

    Core --> PG[("PostgreSQL + pgvector")]
    RAG --> PG

    PG --> Worker["Celery Worker & Beat"]
    Worker --> Redis[("Redis")]
    Redis --> WS["WebSocket Gateway"]
    WS --> Client

    Agent -.-> LLM["Configurable LLM Provider"]
```

### Engineering Highlights

- **Concurrency control:** PostgreSQL GiST exclusion constraints
  prevent overlapping room reservations at the database level.
- **Transactional integrity:** Row-level locking and atomic stock
  deductions protect inventory under concurrent requests.
- **Reliable automation:** Transactional outbox, idempotent operations,
  bounded retries, and dead-letter handling.
- **Real-time synchronization:** Redis Pub/Sub and authenticated
  WebSocket connections with reconnect recovery.
- **Secure multi-tenancy:** JWT authentication, role-based authorization,
  tenant-scoped queries, and composite foreign keys.
- **AI safety:** Strict tool schemas, execution budgets, permission
  boundaries, and explicit confirmation for paid actions.

[Architecture and demo documentation](docs/architecture_and_demo.md)

## AI System

The concierge combines a LangGraph supervisor, specialized execution
nodes, hybrid retrieval, and validated business tools.

```mermaid
sequenceDiagram
    participant G as Guest
    participant A as AI Supervisor
    participant R as RAG
    participant T as Tool Executor
    participant D as Database

    G->>A: Send towels and tell me breakfast timings
    A->>R: Retrieve hotel policy
    R-->>A: Grounded answer with citations
    A->>T: Create housekeeping request
    T->>D: Validate and persist
    D-->>T: Request created
    T-->>A: Verified execution result
    A-->>G: Consolidated response
```

**Retrieval:** Hybrid semantic and keyword search using pgvector,
PostgreSQL full-text search, and Reciprocal Rank Fusion.

**Agent orchestration:** Multi-intent routing, structured tool calling,
confirmation-bound mutations, and persistent execution traces.

**Automation:** Celery workers independently handle scheduled
reminders, overdue requests, inventory alerts, and notifications.

Static hotel knowledge is retrieved through RAG. Live availability,
pricing, orders, and financial records are accessed through
authorized business tools.

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Data | PostgreSQL, pgvector, Redis |
| AI & Retrieval | LangGraph, Hybrid RAG, OpenAI-compatible providers |
| Automation | Celery, Celery Beat, Transactional Outbox |
| Security | Supabase Auth, JWT, RBAC, CSRF protection |
| Testing | Pytest, Playwright, Custom AI Evaluations |
| Infrastructure | Docker, GitHub Actions, Supabase, Upstash |

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 22+
- PostgreSQL with `pgvector` and `btree_gist`
- Redis
- Supabase Auth configuration for staff login

### 1. Clone and configure

```powershell
git clone https://github.com/26rao/stayOS.git
cd stayOS
Copy-Item .env.example .env
```

Configure the database, Redis, authentication, and AI provider
settings in `.env`.

Start local infrastructure with Docker, or configure the supported
managed Supabase and Upstash services.

```powershell
docker compose up -d
```

### 2. Start the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

alembic upgrade head
python -m app.db.seed

uvicorn app.main:app --reload --port 8000
```

### 3. Start automation services

Run the worker and scheduler in separate terminals from `backend/`,
using the activated virtual environment.

```powershell
celery -A app.workflows.celery_app worker --loglevel=info --pool=solo
```

```powershell
celery -A app.workflows.celery_app beat --loglevel=info
```

### 4. Start the frontend

From the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

| Service | URL |
| :--- | :--- |
| Application | http://localhost:3000 |
| OpenAPI / Swagger | http://localhost:8000/docs |
| Liveness | http://localhost:8000/health |
| Readiness | http://localhost:8000/health/ready |

For demo credentials, staff onboarding, cloud configuration, and
the complete guest-to-checkout workflow, see the
[development and demo guide](docs/architecture_and_demo.md).

## Evaluation

StayOS includes a reproducible evaluation framework with
**56 synthetic scenarios**, divided into development and held-out sets.

### Deterministic AI Benchmark

| Metric | Baseline | LangGraph / Hybrid |
| :--- | ---: | ---: |
| Tool selection accuracy | 76.92% | 100% |
| Exact tool argument accuracy | 73.53% | 100% |
| Verified task completion | 83.87% | 100% |
| Unauthorized action rejection | 100% | 100% |
| Hybrid RAG Recall@5 | — | 100% |
| Hybrid RAG groundedness | — | 97.06% |

These results use deterministic adapters to verify retrieval,
routing, authorization, and database execution invariants.
They do not represent live foundation-model accuracy.

[Full evaluation report](docs/evaluation_report.md)

## Testing & Reliability

| Verification | Recorded Result |
| :--- | :--- |
| Backend automated tests | 37 passed |
| Frontend production build | 15 routes |
| TypeScript validation | Passed |
| Playwright browser test | Passed — mocked API |
| Concurrent room booking | 1 successful booking, 7 conflicts |
| Backup and restore drill | Checksum verified |
| Secret scanning | Passed |

Run the backend suite against a separate test database:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Frontend verification:

```powershell
cd frontend
npm run typecheck
npm run build
npx playwright test
```

CI: [GitHub Actions](https://github.com/26rao/stayOS/actions)

## Repository Structure

```text
stayOS/
├── backend/       # FastAPI, domain services, agents, RAG
├── frontend/      # Guest, staff and owner portals
├── evaluations/   # AI benchmarks and regression datasets
├── docs/          # Architecture and technical documentation
├── .github/       # Continuous integration
├── compose.yaml   # Local infrastructure
└── render.yaml    # Deployment configuration
```

## Documentation

| Resource | Description |
| :--- | :--- |
| [Architecture & Demo](docs/architecture_and_demo.md) | System design, deployment and product walkthrough |
| [AI Evaluation](docs/evaluation_report.md) | Evaluation methodology and benchmark results |
| [Implementation Plan](IMPLEMENTATION_PLAN.md) | Technical specification and milestones |
| [Development Log](PROGRESS.md) | Implementation history and verification |
| [Deployment](render.yaml) | API, worker and scheduler configuration |

## Roadmap

- [x] Core hotel management and guest QR workflows
- [x] Real-time operations and asynchronous automation
- [x] Hybrid RAG and agentic concierge
- [x] Billing, inventory and business intelligence
- [x] Deterministic AI evaluations and CI
- [ ] Live-model integration and benchmarking
- [ ] Public deployment and live integration verification
- [ ] Commercial pilot validation

## License

All rights reserved. No open-source license has been established.

<div align="center">

**StayOS**

Built around reliable software engineering,
intelligent automation, and measurable AI performance.

</div>
