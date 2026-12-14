# StayOS Free Portfolio Deployment Guide

Deploy StayOS completely free without adding billing methods using **Vercel Hobby** (Next.js frontend), **Render Free Web Service** (FastAPI API), **Supabase Free** (PostgreSQL + Auth), **Upstash Free** (TLS Redis), and **Groq Cloud Free** (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`).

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
| **Embeddings** | Render Free constraint | Local `all-MiniLM-L6-v2` measured `498–500 MB` RSS (`644 MB` peak) | Set `RAG_EMBEDDING_PROVIDER=fake` on Render `512 MB` Free; hybrid keyword+RRF still works (`100%` Recall@5) |
| **Background Jobs** | Local Demo Mode | Render Free has no background workers | `OUTBOX_INLINE_PUBLISH=true` handles live WebSockets on Render; run Celery Worker + Beat locally during live demos |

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
| `COOKIE_SAMESITE` | `auto` | Emits `SameSite=None; Secure` automatically for HTTPS Vercel <-> Render cookies |
| `FRONTEND_BASE_URL` | `https://<your-app>.vercel.app` | **Required so room QR codes embed the Vercel URL, not `localhost`** |
| `CORS_ORIGINS` | `https://<your-app>.vercel.app` | Exact HTTPS Vercel origin (comma-separated if adding a custom domain; `*` is disallowed) |
| `SUPABASE_URL` | `https://<PROJECT_REF>.supabase.co` | Used to derive JWKS and issuer |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Matches Supabase access tokens |
| `RAG_PROVIDER` | `groq` | Uses Groq Cloud OpenAI-compatible API |
| `AGENT_PROVIDER` | `groq` | Routes guest & booking assistants via Groq |
| `RAG_EMBEDDING_PROVIDER` | `fake` | Keeps API RAM under Render's `512 MB` limit (~`100 MB` vs `~500–644 MB` for local MiniLM) |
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

## 4. Free Live Demo Mode (Optional Local Worker + Beat)

Render Free runs the API with `OUTBOX_INLINE_PUBLISH=true`, so WebSockets (`/ws/hotels/{id}`, `/ws/guest`) already update live in real time over `wss://` with zero background worker.

If you also want scheduled Beat jobs (overdue task escalations, low-stock alerts, arrival reminders) active during a live portfolio walkthrough without paying for Render workers, run Celery Worker + Beat **locally** pointed at your hosted demo `.env` (`DATABASE_URL` + `REDIS_URL`):

```powershell
# Terminal A (local laptop -> hosted Supabase + Upstash)
cd backend
.\.venv\Scripts\celery.exe -A app.workflows.celery_app worker --loglevel=info --pool=solo

# Terminal B (local laptop -> hosted Supabase + Upstash)
cd backend
.\.venv\Scripts\celery.exe -A app.workflows.celery_app beat --loglevel=info
```

Because outbox rows already processed inline carry `processed_at != NULL`, the local worker skips them without duplicate notifications.

---

## 5. Cross-Site Security Verification (`vercel.app` <-> `onrender.com`)

- **HTTPS & WSS:** `frontend/lib/useRealtimeSync.ts` converts `https://<api>.onrender.com` to `wss://<api>.onrender.com/api/v1/ws/...`.
- **Cross-site Cookies & CSRF:** Because `*.vercel.app` and `*.onrender.com` are cross-site, `COOKIE_SAMESITE=auto` emits `SameSite=None; Secure; HttpOnly` on `stayos_guest_session` and `SameSite=None; Secure` on `stayos_csrf_token`. `frontend/app/guest/access/page.tsx` caches the exchanged `csrf_token` in `sessionStorage` so `guestFetch` still sends `X-CSRF-Token` cross-origin while `Origin` checks in `backend/app/core/security.py` reject unauthorized origins (`403 csrf_invalid_origin`).
- **QR Codes:** `generate_room_qr` uses `FRONTEND_BASE_URL`, producing `https://<your-app>.vercel.app/guest/access?hotel=banyan-courtyard-demo&room=203` (scan directly with a phone).

---

## 6. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| First API call takes ~30–50s or times out | Render Free Web Service spun down after 15 min idle | Hit `/health` first to wake Render before starting a live demo |
| `alembic upgrade head` hangs or fails advisory lock | Using Supabase Transaction Pooler port `6543` | Switch `DATABASE_URL` to Supabase **Session Pooler port `5432`** |
| `502` or OOM restart on Render Free | Real `sentence-transformers` exceeds `512 MB` RAM (`~500–644 MB` RSS) | Ensure Render installs `requirements.txt` only and sets `RAG_EMBEDDING_PROVIDER=fake` |
| `403 csrf_invalid` or missing guest cookie across domains | `CORS_ORIGINS` / `FRONTEND_BASE_URL` still set to `http://localhost:3000` or `COOKIE_SAMESITE=lax` | Set `FRONTEND_BASE_URL` and `CORS_ORIGINS` to exact `https://<your-app>.vercel.app` and `COOKIE_SAMESITE=auto` (or `none`) |
| `429 llm_quota_exhausted` during concierge demo | Groq free tier `8,000` TPM / `1,000` RPD reached | Wait `Retry-After` window (~few seconds for TPM) or switch `RAG_CHAT_MODEL=openai/gpt-oss-20b` |
| WebSocket stays `"reconnecting"` | `NEXT_PUBLIC_API_BASE_URL` has trailing slash or non-`rediss://` Upstash URL | Ensure `NEXT_PUBLIC_API_BASE_URL=https://<api>.onrender.com` and Upstash URL uses `rediss://` |
