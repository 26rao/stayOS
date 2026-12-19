# StayOS Free Portfolio Deployment Guide

Deploy StayOS completely free without adding billing methods using **Vercel Hobby** (Next.js frontend), **Render Free Web Service** (FastAPI API), **Supabase Free** (PostgreSQL + Auth), **Upstash Free** (TLS Redis + QStash HTTP cron), and **Groq Cloud Free** (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`).

> **Scope & Safety Notice:** Deploy against an **isolated demo database** seeded solely with synthetic fixtures (*The Banyan Courtyard (Demo)*). Never load real guest PII or live payment keys into a portfolio deployment.

---

## 1. Free-Tier Architecture & Constraints

| Component | Free Platform | Memory / Quota Constraints | Configuration Choice |
| --- | --- | --- | --- |
| **Frontend** | Vercel Hobby | Static/SSR Next.js, HTTPS CDN | Root directory `frontend/` |
| **API** | Render Free Web Service | `512 MB` RAM, spins down after 15 min idle | `render.yaml` (`plan: free`, binds `0.0.0.0:$PORT`, `OUTBOX_INLINE_PUBLISH=true`) |
| **Database & Auth** | Supabase Free | `500 MB` DB, pauses after 7 days inactivity | Separate demo project; Session Pooler `:5432` (`sslmode=require`) |
| **Redis** | Upstash Free | TLS `rediss://`, daily command cap | Used for Pub/Sub WebSockets, rate limiting, and optional Celery |
| **LLM Inference** | Groq Cloud Free | `8,000` TPM / `1,000` RPD (`gpt-oss-120b`) | `RAG_PROVIDER=groq`, `AGENT_PROVIDER=groq`, `LLM_API` |
| **Embeddings** | FastEmbed ONNX (`fastembed==0.10.0`) | PyTorch `sentence-transformers` measured `498–500 MB` RSS (`644 MB` peak); FastEmbed `all-MiniLM-L6-v2` measured `204.9 MB` RSS (`237.4 MB` peak) | `RAG_EMBEDDING_PROVIDER=fastembed` delivers real CPU 384-dim `pgvector` embeddings inside Render's `512 MB` limit |
| **Background Jobs** | Upstash QStash (`AUTOMATION_SCHEDULER=qstash`) | Render Free has no background workers; QStash free tier allows `<= 10` schedules and daily quota | `OUTBOX_INLINE_PUBLISH=true` powers immediate WebSockets; 4 signed QStash cron schedules (`149` msgs/day total) run outbox sweep, escalations, low-stock, and arrival reminders |

*(Future paid upgrade topology with dedicated `stayos-worker` and `stayos-scheduler` is preserved in [render.production.yaml](../render.production.yaml).)*

---

## 2. Deployment Sequence

### Step 1 — Supabase (Isolated Demo PostgreSQL + Auth)
1. Create a **dedicated Supabase demo project** (distinct from any `TEST_DATABASE_URL` project). Do **not** upgrade or add billing.
2. Open **SQL Editor** and enable the required extensions:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   CREATE EXTENSION IF NOT EXISTS btree_gist;
   ```
3. Copy the **Session Pooler** URI (port **`5432`**, IPv4-compatible — do **not** use Transaction Pooler `:6543`, which breaks Alembic & advisory locks):
   `postgresql://postgres.<PROJECT_REF>:<DB_PASSWORD>@aws-0-<REGION>.pooler.supabase.com:5432/postgres`
4. Under **Project Settings -> API**, copy:
   - **Project URL** (`https://<PROJECT_REF>.supabase.co`)
   - **Publishable / anon key**
5. Under **Authentication -> Users -> Add user**, create your synthetic demo staff/owner user (`demo-owner@example.com` + password) and copy its **User UUID**.
6. *(After deploying Vercel in Step 4)* Go to **Authentication -> URL Configuration** and set:
   - **Site URL:** `https://<your-app>.vercel.app`
   - **Redirect URLs:** `https://<your-app>.vercel.app/**`

---

### Step 2 — Upstash Redis
1. Create a free Redis database in **Upstash**.
2. Copy the **TCP TLS URL** (`rediss://default:<UPSTASH_PASSWORD>@<ENDPOINT>.upstash.io:6379`) — do **not** copy the `https://` REST URL.

---

### Step 3 — Render Free Web Service (FastAPI Backend)
You can either deploy via **New -> Blueprint** selecting [render.yaml](../render.yaml), or create **New -> Web Service** manually with:

| Render Setting | Value |
| --- | --- |
| **Root Directory** | `backend` |
| **Runtime** | `Python 3` (select `3.12` via `PYTHON_VERSION=3.12.8` if needed) |
| **Instance Type** | `Free` (`$0/month`, `512 MB` RAM) |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'` |
| **Health Check Path** | `/health/ready` |

Set these **Environment Variables** on Render (replace placeholders with your actual demo URLs/keys):

| Variable | Value / Source | Notes |
| --- | --- | --- |
| `APP_ENV` | `production` | Enforces `Secure` cookies and **blocks `demo_reset.py`** |
| `LOG_LEVEL` | `INFO` | Structured PII-redacted JSON logs |
| `DATABASE_URL` | Supabase Session Pooler `:5432` URI | SSL normalized automatically |
| `REDIS_URL` | Upstash `rediss://...` URI | Used for rate limits & WSS Pub/Sub |
| `DB_POOL_SIZE` | `3` | Fits free Supabase session pooler limits |
| `DB_MAX_OVERFLOW` | `2` | Caps max concurrent API connections |
| `OUTBOX_INLINE_PUBLISH` | `true` | Publishes WebSocket & notification outbox events immediately without a paid worker |
| `AUTOMATION_SCHEDULER` | `qstash` | Enables signed QStash callbacks and disables Celery Beat to prevent duplicate scheduling |
| `BACKEND_PUBLIC_URL` | `https://<your-api>.onrender.com` | Canonical HTTPS URL verified against QStash JWT `sub` claim (set once Render URL exists) |
| `QSTASH_URL` | `https://qstash.upstash.io` | Upstash QStash REST endpoint |
| `QSTASH_TOKEN` | `<YOUR_QSTASH_TOKEN>` | QStash REST API token (Secret — never expose on frontend) |
| `QSTASH_CURRENT_SIGNING_KEY` | `<YOUR_QSTASH_CURRENT_KEY>` | HS256 JWT verification key for `Upstash-Signature` (Secret) |
| `QSTASH_NEXT_SIGNING_KEY` | `<YOUR_QSTASH_NEXT_KEY>` | Secondary QStash signing key for zero-downtime key rotation (Secret) |
| `COOKIE_SAMESITE` | `auto` | Controls direct FastAPI clients. The guest web gateway applies host-only `SameSite=Lax` cookies on the frontend origin. |
| `FRONTEND_BASE_URL` | `https://<your-app>.vercel.app` | **Required so room QR codes embed the Vercel URL, not `localhost`** |
| `CORS_ORIGINS` | `https://<your-app>.vercel.app` | Exact HTTPS Vercel origin (comma-separated if adding a custom domain; `*` is disallowed) |
| `SUPABASE_URL` | `https://<PROJECT_REF>.supabase.co` | Used to derive JWKS and issuer |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Matches Supabase access tokens |
| `RAG_PROVIDER` | `groq` | Uses Groq Cloud OpenAI-compatible API |
| `AGENT_PROVIDER` | `groq` | Routes guest & booking assistants via Groq |
| `RAG_EMBEDDING_PROVIDER` | `fastembed` | Lightweight ONNX `all-MiniLM-L6-v2` (`204.9 MB` RSS / `237.4 MB` peak, fits Render `512 MB`) |
| `RAG_CHAT_MODEL` | `openai/gpt-oss-120b` | Alternative: `openai/gpt-oss-20b` |
| `LLM_API` | `<YOUR_GROQ_API_KEY>` | Existing Groq key variable (Secret) |
| `RATE_LIMIT_ENABLED` | `true` | Protects public/auth/AI endpoints from abuse |
| `RATE_LIMIT_AI_PER_MINUTE` | `12` | Protects Groq `8,000` TPM free tier |
| `LLM_SESSION_REQUEST_BUDGET` | `200` | Caps per-process AI calls |
| `LLM_SESSION_TOKEN_BUDGET` | `100000` | Caps per-process AI tokens |
| `RAZORPAY_WEBHOOK_SECRET` | *(optional / empty)* | Only set if testing sandbox webhooks |

Verify Render came up cleanly:
- `https://<your-api>.onrender.com/health` -> `{"status":"ok"}`
- `https://<your-api>.onrender.com/health/ready` -> `{"status":"ready","postgres":"ok","extensions":["btree_gist","vector"],"missing_extensions":[],"redis":"ok"}`

---

### Step 4 — Vercel Hobby (Next.js Frontend)
1. Import the GitHub repository in **Vercel -> Add New Project**.
2. Set **Root Directory** to **`frontend`**.
3. Keep default Next.js build settings (`npm run build`).
4. Add **Environment Variables** (client-safe `NEXT_PUBLIC_*` only — **never** add `DATABASE_URL`, `REDIS_URL`, `LLM_API`, `SUPABASE_JWT_SECRET`, or `RAZORPAY_WEBHOOK_SECRET` on Vercel):

| Vercel Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | `https://<your-api>.onrender.com` |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://<PROJECT_REF>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | `<SUPABASE_ANON_KEY>` |

5. Deploy on Vercel Hobby (`https://<your-app>.vercel.app`), then copy that exact URL back into:
   - Render `CORS_ORIGINS` and `FRONTEND_BASE_URL` (redeploy Render so QR codes & CORS update)
   - Supabase **Authentication -> URL Configuration** (`Site URL` and `Redirect URLs`)

---

## 3. Initial Demo Seeding & Safe Local Operations

Run migrations, seed the fictional 12-room hotel, and onboard your Supabase demo owner UUID **from your local machine** pointing to the isolated demo `DATABASE_URL`:

```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.seed --owner-user-id <YOUR_SUPABASE_DEMO_USER_UUID>
```

> **Security guardrails:**
> - **No public onboarding / reset endpoints exist.** Staff memberships and demo resets run only via CLI with direct DB credentials.
> - **Destructive reset blocked in production:** `scripts/demo_reset.py --confirm-demo` refuses execution whenever `APP_ENV=production`. To intentionally reset the isolated demo database from your laptop during rehearsal, run with `APP_ENV=demo` locally:
>   ```powershell
>   $env:APP_ENV="demo"
>   .\.venv\Scripts\python.exe scripts/demo_reset.py --confirm-demo --owner-user-id <YOUR_SUPABASE_DEMO_USER_UUID>
>   ```
>   Leave `APP_ENV=production` on Render at all times.

---

## 4. Hosted QStash Schedules & Optional Local Celery

StayOS supports **either** `AUTOMATION_SCHEDULER=qstash` (hosted free tier on Render) **or** `AUTOMATION_SCHEDULER=celery` (local worker + Beat or paid `render.production.yaml`), enforced server-side so both schedulers never fire duplicate jobs:
- When `AUTOMATION_SCHEDULER=qstash`, Celery Beat registers an empty schedule and Celery tasks refuse execution (`RuntimeError`).
- When `AUTOMATION_SCHEDULER=celery`, `/api/v1/internal/qstash/*` rejects callbacks with `409 scheduler_mode_mismatch`.

### Register QStash schedules (after Render backend URL is live)

Once `https://<your-api>.onrender.com` is live and `BACKEND_PUBLIC_URL`, `QSTASH_TOKEN`, `QSTASH_CURRENT_SIGNING_KEY`, and `QSTASH_NEXT_SIGNING_KEY` are configured on Render:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts/qstash_schedules.py --sync --backend-url https://<your-api>.onrender.com
.\.venv\Scripts\python.exe scripts/qstash_schedules.py --list
```

Expected schedule configuration (`4` schedules, `149` calls/day total):

| Schedule ID | Cron (UTC) | Endpoint | Purpose |
| --- | --- | --- | --- |
| `stayos-outbox` | `*/30 * * * *` | `/api/v1/internal/qstash/outbox` | Catch-up outbox sweep alongside inline publishing |
| `stayos-overdue-tasks` | `*/15 * * * *` | `/api/v1/internal/qstash/overdue-tasks` | Overdue task escalation notifications |
| `stayos-low-stock` | `0 */6 * * *` | `/api/v1/internal/qstash/low-stock` | Inventory low-stock alert notifications |
| `stayos-arrival-reminders` | `0 8 * * *` | `/api/v1/internal/qstash/arrival-reminders` | Pre-arrival reminders (`dedupe_key` protected) |

The 2026-12-16 read-only check returned `200` for both the schedule list and delivery logs. The configured QStash account had no schedules targeting `https://stayos-api-p5sf.onrender.com/api/v1/internal/qstash/`. Verify the approved demo account and Render environment before registering schedules. Registration starts automation against the destination, so obtain approval first.

### Optional local Celery mode (development only)

Keep `AUTOMATION_SCHEDULER=celery` in local `.env` if developing against Celery Worker + Beat without QStash:

```powershell
# Terminal A (local laptop -> hosted Supabase + Upstash)
cd backend
.\.venv\Scripts\celery.exe -A app.workflows.celery_app worker --loglevel=info --pool=solo

# Terminal B (local laptop -> hosted Supabase + Upstash)
cd backend
.\.venv\Scripts\celery.exe -A app.workflows.celery_app beat --loglevel=info
```

Never run local Celery Beat while QStash schedules are also active against the same database (`notification.dedupe_key` and `outbox.processed_at` protect data integrity, and `AUTOMATION_SCHEDULER` prevents dual scheduling).

---

## 5. Cross-Site Security Verification (`vercel.app` <-> `onrender.com`)

- The guest web app sends HTTP requests to the allowlisted Next.js guest gateway on its own origin. The gateway strips session tokens from the browser response body and issues host-only cookies with `SameSite=Lax` and `Secure` on HTTPS. The guest session cookie remains `HttpOnly`. The CSRF cookie supplies `X-CSRF-Token`, and FastAPI still validates the token pair and allowed origin. [HTTP cookies](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cookies)
- Guest WebSockets connect directly to Render through the existing WebSocket URL. A same-origin HTTP request fetches a 30-second ticket, which the browser sends in the handshake subprotocol. Redis consumes it once. Existing staff connections and QStash destinations stay on Render.
- Deploy the API before the new frontend because the gateway uses the guest ticket and session-lock routes. A guest who entered on a previous release may need a fresh code when switching to the first-party session.
- **QR Codes:** `generate_room_qr` uses `FRONTEND_BASE_URL`, producing `https://<your-app>.vercel.app/guest/access?hotel=banyan-courtyard-demo&room=203` (scan directly with a phone).

---

## Reservation migration recovery

Before releasing migrations `0014` and `0015`, take a private custom-format PostgreSQL backup of the application `public` schema. Record its SHA-256 and verify the archive listing and that `pg_restore` can read the entire archive. Keep the backup outside Git. Supabase Auth and other managed schemas are outside this archive, and these migrations operate on application tables. [PostgreSQL backup guide](https://www.postgresql.org/docs/18/app-pgdump.html)

If startup fails, check Render logs and `alembic current` before retrying. Each revision is transactional, so an interrupted upgrade can leave the recorded revision at `0013` or `0014`. Resolve the error and apply the remaining additive revision. If application rollback is needed, use the previous compatible build while retaining the schema and any new bookings. A schema downgrade after group bookings have started would discard their group links.

If recovery requires the archive, restore to a fresh isolated PostgreSQL database with matching pgvector and `btree_gist` dependencies. Use `pg_restore --exit-on-error --single-transaction --no-owner --no-privileges` and supply the connection through the operator's private PostgreSQL configuration. Verify the revision, historical pricing, reservation and stay relationships, invoice and payment totals, and memberships before an approved switchover. Preserve writes made after the backup and account for the production Auth project when choosing a recovery target. [PostgreSQL restore guide](https://www.postgresql.org/docs/18/app-pgrestore.html)

## 6. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| First API call takes ~30–50s or times out | Render Free Web Service spun down after 15 min idle | Hit `/health` first to wake Render before starting a live demo |
| `alembic upgrade head` hangs or fails advisory lock | Using Supabase Transaction Pooler port `6543` | Switch `DATABASE_URL` to Supabase **Session Pooler port `5432`** |
| `502` or OOM restart on Render Free | Using PyTorch `requirements-embeddings.txt` instead of default `fastembed` | Ensure Render installs `requirements.txt` only and sets `RAG_EMBEDDING_PROVIDER=fastembed` (`~205 MB` RSS vs `~500–644 MB` for PyTorch) |
| `401 invalid_qstash_signature` on QStash callbacks | `BACKEND_PUBLIC_URL` missing/mismatched or wrong `QSTASH_*_SIGNING_KEY` | Verify `BACKEND_PUBLIC_URL=https://<your-api>.onrender.com` (no trailing slash) and copy current + next signing keys from Upstash Console |
| `409 scheduler_mode_mismatch` on `/api/v1/internal/qstash/*` | `AUTOMATION_SCHEDULER` still set to `celery` | Set `AUTOMATION_SCHEDULER=qstash` on Render (and do not run local Celery Beat simultaneously) |
| `403 csrf_invalid` or missing guest session | The frontend origin or first-party cookie is missing or the CSRF header does not match | Set `FRONTEND_BASE_URL` and `CORS_ORIGINS` to the exact deployed frontend. Verify the exchange response sets both cookies under the frontend host and `/api/v1/guest/me` succeeds. |
| `429 llm_quota_exhausted` during concierge demo | Groq free tier `8,000` TPM / `1,000` RPD reached | Wait `Retry-After` window (~few seconds for TPM) or switch `RAG_CHAT_MODEL=openai/gpt-oss-20b` |
| WebSocket stays `"reconnecting"` | `NEXT_PUBLIC_API_BASE_URL` has trailing slash or non-`rediss://` Upstash URL | Ensure `NEXT_PUBLIC_API_BASE_URL=https://<api>.onrender.com` and Upstash URL uses `rediss://` |
