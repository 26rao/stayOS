<div align="center">

# StayOS

### Hotel operations from booking to checkout

StayOS connects direct reservations, front-desk check-in, QR guest services, department queues, billing, and property analytics for independent hotels. The live demo runs The Banyan Courtyard, a fictional property with 12 rooms and simulated payments.

[**Open StayOS**](https://stay-os-eight.vercel.app/) · [**Five-minute demo**](docs/architecture_and_demo.md#3-five-minute-live-demo) · [**API readiness**](https://stayos-api-p5sf.onrender.com/health/ready)

[![CI](https://github.com/26rao/stayOS/actions/workflows/ci.yml/badge.svg)](https://github.com/26rao/stayOS/actions/workflows/ci.yml)
![Next.js](https://img.shields.io/badge/Next.js-16-171A19?logo=nextdotjs)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-005C53?logo=fastapi)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-284B63?logo=postgresql)

</div>

[![The live StayOS landing page](docs/screenshots/stabilization/landing.jpg)](https://stay-os-eight.vercel.app/)

## Product

| Customer booking | Front-desk guest access |
| --- | --- |
| ![Live booking page with prices and availability grouped by room category](docs/screenshots/stabilization/booking.jpg) | ![Live reception drawer showing a room QR and separate credential controls](docs/screenshots/stabilization/reception-qr.png) |
| Compare room quantities, extra beds, alternative dates, and split stays. | Check in, issue an expiring one-time code, and hand the room QR to the guest. |

| Kitchen queue | Guest order tracking |
| --- | --- |
| ![Live kitchen queue showing the room 105 ticket in the incoming lane](docs/screenshots/stabilization/kitchen.jpg) | <img src="docs/screenshots/stabilization/guest-order.jpg" width="245" alt="Live mobile guest portal showing a delivered order and a completed housekeeping request"> |
| Accept and fulfill orders while inventory and billing track the underlying transaction. | Follow dining and service requests from the room. |

Screenshots show the hosted synthetic property. Customer credentials and guest names are omitted or masked.

Managers coordinate arrivals, room readiness, and departmental work. Housekeeping and maintenance work in dedicated queues. Owners review revenue, collected payments, occupancy, ADR, RevPAR, stock, and feedback. [Owner overview fixture](docs/screenshots/owner-overview-desktop.png) · [Manager workspace fixture](docs/screenshots/manager-hub-tablet.png) · [Reception calendar fixture](docs/screenshots/reception-timeline.png)

## Workflow

**Book → Check in → Exchange guest code → Order or request service → Fulfill → Invoice → Check out**

- **Reservations.** PostgreSQL exclusion constraints prevent room overlap. Group reservations commit atomically, and extra-bed allocations lock shared inventory for the full stay.
- **Guest access.** A room QR opens the portal. A separate single-use code establishes a Secure, HttpOnly session scoped to the stay. Checkout revokes it.
- **Operations.** Stock reservation and order creation commit together. A transactional outbox publishes through Redis to authenticated WebSockets. Clients refetch authorized state. The kitchen retrieves active tickets independently of recent closed orders.
- **Billing.** Delivered orders become itemized invoice charges. The demo uses manual simulated settlement.

## Architecture

![Dark StayOS architecture diagram showing Vercel, Render, Supabase, Redis, QStash and Groq](docs/assets/architecture.svg)

Vercel runs Next.js and the same-origin guest gateway. Render runs FastAPI, using Supabase for staff identity and PostgreSQL for tenant data. QStash delivers signed hosted jobs and retries. Optional Celery and Beat are reserved for local development. [System design](docs/architecture_and_demo.md)

**AI and RAG.** LangGraph routes a verified guest or public booking session to scoped tools. FastEmbed vectors, PostgreSQL full-text search and reciprocal-rank fusion ground policy answers with citations. Business services validate live prices and actions. Booking and paid dining execute only after explicit confirmation. [Evaluation methodology and live Groq results](docs/live_groq_evaluation_report.md)

## Verified release

- Hosted QA caught a kitchen ticket that fell outside the first 100 of 108 orders. The deployed fix surfaced it, and an authenticated guest reconnected and recovered a missed Preparing update. Delivery posted one charge to the folio.
- Four targeted PostgreSQL order and billing tests and two targeted kitchen browser tests passed locally. The [release CI run](https://github.com/26rao/stayOS/actions/runs/50820928685) passed the backend and frontend jobs.
- Hosted QA covers QR exchange, refresh, role restrictions, grounded policy retrieval, and simulated billing. The [QA report](docs/live-qa-report.md) distinguishes live runs, fixture coverage, and checks that remain open.
- The controlled demo refresh left 138 reservations, six active stays, and eight active policy documents. [Refresh scope and integrity checks](docs/controlled-demo-reset.md)

Free hosting can cold-start. The physical iPhone check is separate from mobile browser coverage. The demo contains synthetic data and does not accept real payments.

## Run locally

Requires Python 3.12+, Node.js 22+, PostgreSQL with pgvector and btree_gist, and Redis. Configure `.env` from `.env.example` before running. Staff sign-in requires a Supabase Auth project and role memberships.

```powershell
docker compose up -d
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload
```

In a second terminal, run `npm ci` and `npm run dev` from `frontend`. Open [localhost:3000](http://localhost:3000). Use a separate `TEST_DATABASE_URL` for PostgreSQL tests.

## Demo Access

[Explore StayOS](https://stay-os-eight.vercel.app/) · [Staff Login](https://stay-os-eight.vercel.app/login)

StayOS provides six role-specific workspaces for a simulated boutique hotel.

| Role | Demo account |
|---|---|
| Owner | `owner@stayos.example` |
| Manager | `manager@stayos.example` |
| Reception | `reception@stayos.example` |
| Kitchen | `kitchen@stayos.example` |
| Housekeeping | `housekeeping@stayos.example` |
| Maintenance | `maintenance@stayos.example` |

Demo credentials are available upon request.

Public room booking and the booking assistant can be explored without authentication.

All hotel records are synthetic, and payments are simulated.


[Deployment](docs/deployment.md) · [Seed and demo setup](docs/premium-demo.md) · [Controlled data refresh](docs/controlled-demo-reset.md) · [Engineering progress](PROGRESS.md)

All rights reserved. No open-source license has been established.
