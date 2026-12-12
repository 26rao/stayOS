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
