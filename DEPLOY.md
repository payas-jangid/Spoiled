# Deploying Spoiled to Vercel & Cloud Infrastructure

Spoiled runs seamlessly in production by hosting the static **React + Vite UI** on **Vercel** and the stateful **FastAPI + WebSocket + Worker** backend on a Docker-friendly host (**Render**, **Railway**, or **Fly.io**) backed by managed **pgvector PostgreSQL** and **Redis**.

> **Why keep FastAPI outside Vercel Serverless?**  
> Watch-Club rooms use stateful long-lived WebSockets (`/api/v1/ws/rooms/{room_id}`) backed by Redis Pub/Sub, while Q&A streams SSE tokens (`POST /ask`). Running `backend/Dockerfile` in a container host preserves **every feature** (WebSockets, SSE, Redis Streams worker, and `pgvector` HNSW).

---

## 1. Provision Free-Tier Managed Databases

1. **PostgreSQL + `pgvector` (Neon or Supabase):**
   - Enable `pgvector` (`CREATE EXTENSION IF NOT EXISTS vector;`) or let Spoiled's first migration enable it.
   - Paste Neon/Supabase's connection string (`postgresql://...?sslmode=require`) directly — `Spoiled` automatically converts `postgresql://` + `sslmode=require` for `asyncpg`.
2. **Redis (Upstash):**
   - Create a Redis database and copy `REDIS_URL` (`rediss://default:TOKEN@HOST:6379`).

---

## 2. Deploy the Backend & Worker Container (`backend/Dockerfile`)

Create a Web Service from this repo on **Render**, **Railway**, or **Fly.io**:
- **Root Directory:** `backend` (or repo root pointing to `backend/Dockerfile`)
- **Environment Variables:**
  ```env
  APP_ENV=production
  DATABASE_URL=postgresql+asyncpg://...
  REDIS_URL=rediss://...
  CORS_ORIGINS=https://your-spoiled-app.vercel.app
  SEED_DEMO_ON_STARTUP=true
  EMBEDDING_PROVIDER=mock        # or openai / local
  LLM_PROVIDER=mock              # or openai / gemini / anthropic
  METADATA_PROVIDER=mock         # set to "tmdb" + TMDB_API_KEY for live movie/TV search
  TMDB_API_KEY=
  ```
- **Healthcheck Path:** `/ready`
- `backend/entrypoint.sh` automatically runs `alembic upgrade head` and seeds the demo catalog idempotently before launching `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- *(Optional)* Add a second worker service reusing the same image with `RUN_MIGRATIONS=false`, `SEED_DEMO_ON_STARTUP=false`, and command `python -m app.workers.ingestion_worker`.

---

## 3. Deploy the Frontend on Vercel (`frontend/`)

1. Import the GitHub repository in **Vercel**:
   - **Root Directory:** `frontend`
   - **Framework Preset:** `Vite` (configured automatically via `frontend/vercel.json`)
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
2. Add **Environment Variables** in Vercel:
   ```env
   VITE_API_BASE_URL=https://your-spoiled-backend.onrender.com
   VITE_WS_BASE_URL=wss://your-spoiled-backend.onrender.com
   ```
3. Deploy — then add your generated `https://*.vercel.app` URL to `CORS_ORIGINS` on the backend service.
