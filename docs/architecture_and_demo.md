# StayOS Architecture Decisions, Deployment Guide & Five-Minute Demo

> **Fictional Data Notice**: All seeded rooms, guests, bookings, staff roles, menu items, and policies in **The Banyan Courtyard (Demo)** (`slug: banyan-courtyard-demo`) are synthetic fixtures. Do not load real guest PII or run a commercial pilot until owner UX validation, legal/privacy review, tax configuration, and live payment compliance checks are complete.

---

## 1. Deployment Architecture & Managed Services

| Layer | Runtime / Service | Release & Health Controls | Config |
| --- | --- | --- | --- |
| **Frontend** | Next.js App Router on Vercel (HTTPS) | Built via `npm run build` (`NODE_ENV=production`), `NEXT_PUBLIC_*` build-time env vars | `frontend/` |
| **Backend API** | FastAPI + Uvicorn (`--proxy-headers`) on Render | `preDeployCommand: alembic upgrade head`; health probe `GET /health/ready`; HTTPS TLS termination | `render.yaml`, `backend/Dockerfile` |
| **Async Worker** | Celery Worker (`stayos-worker`) | Polls transactional outbox, dispatches notifications with dedupe keys, publishes Redis events | `render.yaml` (`app.workflows.celery_app`) |
| **Scheduler** | Celery Beat (`stayos-scheduler`) | Runs periodic escalation (60s), low-stock alerts (300s), arrival reminders (3600s) | `render.yaml` (`app.workflows.celery_app`) |
| **PostgreSQL** | Managed Supabase (`pgvector` + `btree_gist`) | Session Pooler `:5432` with `sslmode=require` (supports Alembic & advisory locks) | `DATABASE_URL` |
| **Redis** | Managed Upstash Redis | `rediss://` TLS (`ssl_cert_reqs=required`) for Pub/Sub, Celery broker, and rate limiting | `REDIS_URL` |

### Secret & Environment Hygiene
- Store credentials solely in platform secret managers (`DATABASE_URL`, `REDIS_URL`, `SUPABASE_URL`, `RAZORPAY_WEBHOOK_SECRET`, optional `RAG_API_KEY`); `render.yaml` marks all secrets `sync: false`.
- Set `APP_ENV=production` in production to enforce `Secure` cookies on guest sessions and block demo reset scripts.
- Run `python backend/scripts/secret_scan.py` in CI on every commit.

---

## 2. Seeding & Restricted Demo Reset

1. **Run Alembic migrations** (release step):
   ```powershell
   cd backend
   .\.venv\Scripts\alembic.exe upgrade head
   ```
2. **Seed the fictional 12-room hotel** (`101`–`106` Standard, `201`–`206` Deluxe, 5 staff roles, menu + recipes, inventory, 2 policy PDFs, 3 baseline reservations leaving Room `203` open):
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m app.db.seed --owner-user-id <YOUR_SUPABASE_AUTH_UUID>
   ```
3. **Reset demo data (non-production only)**:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe scripts/demo_reset.py --confirm-demo
   ```
   > **Guardrail**: `demo_reset.py` and `reset_demo_environment()` check `APP_ENV in {"development", "demo", "staging", "test"}` and immediately refuse execution in `APP_ENV=production`, wiping only rows scoped to `banyan-courtyard-demo`.

---

## 3. Five-Minute Live Demo (Phone + Laptop)

**Setup before starting**:
- Laptop signed in as seeded staff/owner via `/login` with `/staff/reservations`, `/staff/kitchen`, `/staff/tasks`, and `/owner/analytics` open in tabs.
- Phone ready to scan the generated room QR or open `/guest/access?hotel=banyan-courtyard-demo&room=203`.

**Walkthrough**:
1. **[0:00–1:00] Public Booking (Phone or Laptop)**:
   - Open `/booking/banyan-courtyard-demo`, search available rooms for today + 2 nights, select **Room 203 (Deluxe)**, submit reservation -> booking reference confirmed (`nightly_rate_snapshot` locked server-side).
2. **[1:00–1:45] Check-in, QR & Credential Exchange (Laptop -> Phone)**:
   - On laptop `/staff/reservations`, click **Check in** on Room `203`, issue an expiring stay credential, and display the Room `203` QR code (static room identifier only — never grants access alone).
   - Scan QR on phone -> opens `/guest/access?hotel=banyan-courtyard-demo&room=203` -> enter issued credential -> `/guest` unlocks (`HttpOnly` session cookie + double-submit `stayos_csrf_token`).
3. **[1:45–3:00] AI Stay Concierge & Live Staff Sync (Phone -> Laptop)**:
   - On phone `/guest`, send multi-intent concierge prompt: *"What time is breakfast, send 2 extra towels, and prepare 1 Masala Chai & Filter Coffee Combo."*
   - Concierge returns grounded breakfast policy citation (from seeded `Dining, Wi-Fi & Housekeeping Guide`), immediately creates housekeeping request for extra towels, and holds the paid order (`Rs 180`) behind explicit confirmation button.
   - Tap **Confirm** on phone -> watch laptop `/staff/kitchen` and `/staff/tasks` update live via WebSockets + Redis Pub/Sub without page reload.
4. **[3:00–4:15] Fulfillment, Billing & Checkout (Laptop)**:
   - Advance kitchen order (`accepted -> preparing -> ready -> delivered`) and housekeeping task (`assigned -> in_progress -> completed`).
   - Open `/staff/billing/<stayId>`, finalize invoice (room nights + delivered order, zero double counting), record manual/sandbox payment, and click **Check out**.
   - Verify Room `203` turns `dirty`, a cleaning task is created atomically, and phone refresh on `/guest` is revoked (`401`).
5. **[4:15–5:00] Owner Analytics, Agent Trace & Evaluation**:
   - Open `/owner/analytics` to show real SQL KPIs (Occupancy, ADR, RevPAR, feedback ratings, low stock).
   - Inspect [docs/evaluation_report.md](evaluation_report.md) comparing keyword/vector/hybrid RAG and routed vs. single-agent tool execution.

---

## 4. Key Architectural Decisions

- **Modular Monolith first**: Single FastAPI deployment organized by domain module (`hotels`, `auth`, `reservations`, `stays`, `orders`, `operations`, `billing`, `analytics`, `realtime`, `rag`, `agents`) keeps transactional boundaries simple while preserving clean interfaces.
- **Database integrity as final arbiter**: PostgreSQL `btree_gist` exclusion constraints prevent overlapping room bookings and `SELECT ... FOR UPDATE` in deterministic item ID order prevents negative kitchen inventory under concurrency.
- **Transactional outbox and Redis Pub/Sub.** Business writes and `outbox_events` commit together. The hosted API publishes minimal events inline, and signed QStash jobs sweep the outbox to recover pending deliveries. WebSockets carry event IDs and state changes.
- **Group booking and reservation recovery.** The public options API and booking assistant read the same tenant-scoped availability and pricing engine. Checkout locks rooms in stable order, and extra-bed bookings also lock the hotel's shared inventory policy. PostgreSQL exclusion constraints still apply to each room and date range. One `booking_groups` row links the room reservations and owns the retry key. Check-in, QR credentials, cancellations and folios operate on individual room reservations. [Hosted demo and verified quotes](premium-demo.md#reservation-recovery-dry-run)
- **Permissioned, Confirmation-Gated AI**: RAG never overrides live prices/availability, tool calls execute existing service functions under verified actor/hotel scope (8-call budget, strict Pydantic args), and paid actions require explicit UI confirmation bound to action ID & payload hash.

---

## 5. Known Limitations & Pilot Gate

- **Deterministic test mode vs. live LLM/embeddings**: Default config uses offline `fake` providers for CI predictability; enabling OpenAI-compatible embeddings requires migrating/matching vector dimensions and setting `RAG_PROVIDER` + `RAG_API_KEY`.
- **In-repo infra scripts vs. live cloud accounts**: External PaaS provisioning (Render/Vercel dashboards and custom HTTPS DNS) requires connecting your own platform accounts; Supabase + Upstash credentials stay outside Git in platform secrets.
- **Pilot prerequisites**: Commercial launch requires legal/privacy review, property-specific GST/invoice tax templates, verified Razorpay live keys, and approved WhatsApp Business templates before switching away from synthetic demo data.
