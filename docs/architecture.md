# StayOS Architecture Decisions, Deployment Guide & Five-Minute Demo

The Banyan Courtyard is fictional. Its rooms, guests, bookings, staff and policies are synthetic. Commercial use requires separate privacy, tax and payment review.

---

## 1. Deployment Architecture & Managed Services

| Layer | Runtime / Service | Release & Health Controls | Config |
| --- | --- | --- | --- |
| **Frontend** | Next.js App Router on Vercel (HTTPS) | Built via `npm run build` (`NODE_ENV=production`), `NEXT_PUBLIC_*` build-time env vars | `frontend/` |
| **Backend API** | FastAPI and Uvicorn on Render | Startup runs `alembic upgrade head`. `GET /health/ready` checks PostgreSQL, extensions, and Redis. | `render.yaml` |
| **Scheduled jobs** | Upstash QStash | Signed HTTP callbacks run outbox replay, overdue escalation, inventory alerts and arrival reminders. | `AUTOMATION_SCHEDULER=qstash` |
| **Database and staff identity** | Supabase PostgreSQL, pgvector, btree_gist and Auth | PostgreSQL enforces booking constraints. FastAPI verifies staff tokens and checks tenant membership. | `DATABASE_URL`, `SUPABASE_URL` |
| **Event delivery** | Upstash Redis and FastAPI WebSockets | The API publishes committed outbox events inline over Redis. Clients refetch authorized snapshots. The kitchen loads active tickets independently of closed history. | `REDIS_URL`, `OUTBOX_INLINE_PUBLISH=true` |
| **AI and retrieval** | LangGraph, Groq and FastEmbed | FastEmbed vectors and Postgres full-text search ground policy answers. Permission-scoped tools read live data and require confirmation for paid actions. | `AGENT_PROVIDER`, `RAG_PROVIDER`, `RAG_EMBEDDING_PROVIDER` |
| **Local automation alternative** | Optional Celery worker and Beat | Enable them only in local environments using `AUTOMATION_SCHEDULER=celery`. | `compose.yaml`, `app.workflows.celery_app` |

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
2. Start with the local seed or use the [premium demo seed](premium-demo.md) for the current 12-room, three-category dataset and all six staff roles.
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m app.db.seed --owner-user-id <YOUR_SUPABASE_AUTH_UUID>
   ```
3. Use the [controlled demo reset proposal](controlled-demo-reset.md) for a hosted refresh. The legacy reset helper deletes memberships and is suitable only for a disposable local environment. The [day-of-demo planner](premium-demo.md#day-of-demo-arrival) usually makes a reset unnecessary for an interview.

---

## 3. Five-Minute Live Demo

Before the demo, run the [read-only arrival planner](premium-demo.md#day-of-demo-arrival) and pick a ready synthetic reservation for the hotel's local date. Open reception, kitchen, housekeeping, and owner in separate signed-in profiles. Use a separate guest profile or phone. Use synthetic records and approved writes for the walkthrough.

1. **0:00–0:45 · Booking.** Search the [customer booking page](https://stay-os-eight.vercel.app/booking/banyan-courtyard-demo) for two nights and four guests. Compare a group quote with an eligible extra bed if available. Show the room allocation and server-calculated total before confirmation.
2. **0:45–1:30 · Check-in.** Find the selected synthetic reservation and check in. Scan or open its room QR, then enter the freshly issued one-time code separately. Refresh to verify the same guest session.
3. **1:30–2:30 · Concierge and orders.** Ask about breakfast and open its citation. Request towels, then choose a currently available menu item and review the total before confirming the simulated order.
4. **2:30–3:45 · Fulfillment.** Watch the order and towel request appear in their staff queues. Advance the kitchen ticket to Delivered and the housekeeping task to Completed. Keep the guest view open to show the automatic updates.
5. **3:45–4:30 · Billing and checkout.** Verify the folio includes room nights and the delivered order once. Record a `manual_demo` settlement, check out, and verify guest access is revoked and a turnover task is created.
6. **4:30–5:00 · Analytics and architecture.** Open owner occupancy, revenue, ADR, or RevPAR. Explain the PostgreSQL reservation constraint, the outbox-to-WebSocket path, and why the assistant uses live tools for prices. [Live Groq evaluation](live_groq_evaluation_report.md)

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
