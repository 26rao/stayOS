# StayOS

Multi-tenant AI hotel operations SaaS for independent 10-30 room properties.

## Prerequisites (local development on Windows / PowerShell)
- Python 3.12+ (`pip` + `venv`)
- Node.js 22+ (`npm`)
- Cloud infrastructure: Supabase (PostgreSQL with `vector` and `btree_gist` extensions) and Upstash (Redis over TLS `rediss://`)
  *(Optional local alternative: `compose.yaml` provides PostgreSQL + `pgvector` and Redis via Docker for CI or offline Docker environments.)*

## Quick start

1. Create local environment file (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill in `DATABASE_URL`, `TEST_DATABASE_URL`, and `REDIS_URL` from your Supabase and Upstash dashboards.

2. Set up the FastAPI backend:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

3. Verify cloud database extensions and Redis TLS connectivity:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe scripts/verify_cloud_infra.py
   ```

4. Run backend unit tests and start the API + outbox publisher worker:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m pytest -v
   .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
   ```
   In a second terminal, run the Celery worker + beat scheduler (or the standalone outbox loop):
   ```powershell
   cd backend
   .\.venv\Scripts\celery.exe -A app.workflows.celery_app worker --loglevel=info --pool=solo
   .\.venv\Scripts\celery.exe -A app.workflows.celery_app beat --loglevel=info
   ```
   - Liveness: `http://localhost:8000/health`
   - Readiness (checks Postgres, `vector`, `btree_gist`, and Redis): `http://localhost:8000/health/ready`

5. Set up and run the Next.js frontend:
   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```
   Verify home page: `http://localhost:3000`

## Demo seeding & restricted reset
Seed the fictional 12-room **The Banyan Courtyard (Demo)** hotel (`101`–`106`, `201`–`206`), five staff roles, menu, inventory, policy PDFs, and sample reservations (leaving Room `203` ready for live booking):
```powershell
cd backend
.\.venv\Scripts\python.exe -m app.db.seed
```
To wipe and re-seed **only** the demo hotel (blocked whenever `APP_ENV=production`):
```powershell
cd backend
.\.venv\Scripts\python.exe scripts/demo_reset.py --confirm-demo
```

## Production deployment
- **Managed data layer**: Supabase PostgreSQL (`vector` and `btree_gist` extensions, Session Pooler `:5432`, `sslmode=require`) + Upstash Redis (`rediss://` TLS).
- **API, Worker & Beat Scheduler**: Configured in [render.yaml](render.yaml) and [backend/Dockerfile](backend/Dockerfile) with `alembic upgrade head` as the pre-deploy release step, `/health/ready` health checks, HTTPS termination, and restricted platform secret env vars (`sync: false`).
- **Frontend**: Deploy `frontend/` to Vercel (or Node 22 host) over HTTPS with `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`, matching `CORS_ORIGINS` on the API.
- **Full demo & architecture notes**: See [docs/architecture_and_demo.md](docs/architecture_and_demo.md).
