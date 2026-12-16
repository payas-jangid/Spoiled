# Spoiled

**A progress-gated, spoiler-safe companion and real-time watch-club engine for shows, movies, anime, and books.**

> **Live Demo:** **[https://spoiled-lake.vercel.app/](https://spoiled-lake.vercel.app/)** *(Frontend on Vercel · FastAPI + WebSockets on Render · `pgvector` on Neon · Redis on Upstash)*

Ever paused halfway through *Dark*, *Attack on Titan*, or *Dune* to look up *"Wait, who is this character again?"*—only for Google autocomplete or a wiki page to spoil the ending? **Spoiled** solves this by enforcing **strict progression boundaries** (`Season / Episode`, `Runtime Timestamp`, or `Book / Chapter`) at the database and retrieval layers so future plot events stay invisible until you reach them.

---

## Key Capabilities

- **Zero-Spoiler Hybrid RAG:** Combines `pgvector` semantic similarity and PostgreSQL `tsvector` full-text search via **Reciprocal Rank Fusion (RRF)**, strictly pre-filtered by `unit_order <= user_progress`.
- **Abstention & Grounded Citations:** Every answer includes clickable episode/chapter citations and explicitly refuses to guess when a fact hasn't happened yet.
- **Progress-Gated Character & Relationship Graph:** Visualizes characters, aliases, and relationships only as they stand *up to your current episode/chapter* (no premature betrayals or secret identities).
- **Spoiler-Safe Watch-Club Rooms:** Real-time WebSocket rooms (scaled with Redis Pub/Sub) where messages are tagged by episode progress and future-episode commentary stays blurred until you unlock it.
- **Progress-Gated Trivia & Mini-Quizzes:** Movies (gated by runtime timestamp e.g. `00:42:00`), TV episodes, and books include spoiler-safe production trivia, easter eggs, and flippable quiz cards.
- **Similar Titles You Might Like (`pgvector` + Optional TMDB):** Combines spoiler-free `pgvector` theme similarity across your library with optional live TMDB movie/TV discovery & recommendations.
- **Incremental Ingestion (`SHA-256`):** Structure-aware chunking with content hashing so re-indexing only embeds modified scenes/chapters.
- **Automated Anti-Spoiler Evals:** Retrieval (`Recall@K`, `MRR`) + adversarial spoiler-leakage test harness targeting **0% future-plot leakage**.

---

## Layered Architecture (Ports & Adapters)

Spoiled is built with strict separation of concerns so new LLM providers, embedders, parsers, or real-time transports can be plugged in without rewriting business logic:

```text
+-------------------------------------------------------------------+
|  Frontend (React + TypeScript + Vite)                             |
|  Q&A | Character Graph | Watch-Club | Trivia | Similar Titles     |
+---------------------------------+---------------------------------+
                                  | HTTP / SSE / WebSockets
+---------------------------------v---------------------------------+
|  API & Workers Layer (backend/app/api, backend/app/workers)       |
|  Thin FastAPI routers, Pydantic schemas, Observability Middleware |
+---------------------------------+---------------------------------+
                                  | calls
+---------------------------------v---------------------------------+
|  Application Services (backend/app/services)                      |
|  Ingestion | Retrieval | Answer | Graph | WatchClub               |
|  Trivia    | Recommendation      | Evals                          |
+---------------------------------+---------------------------------+
                                  | depends ONLY on Ports (Protocols)
+---------------------------------v---------------------------------+
|  Domain Core (backend/app/domain)                                 |
|  Entities (ProgressCursor, StoryChunk, StoryTrivia) & Ports       |
|  Zero dependencies on FastAPI, SQLAlchemy, Redis, or LLM SDKs     |
+---------------------------------+---------------------------------+
                                  ^ implemented by
+---------------------------------+---------------------------------+
|  Infrastructure Adapters (backend/app/adapters)                   |
|  db/ (Postgres+pgvector+tsvector) | cache/ (Redis Streams/PubSub) |
|  embeddings/ (Local/API/Mock)     | llm/ (API/Local/Mock)         |
|  metadata/ (Curated/TMDB)         | ingest/ (SRT/Markdown/JSON)   |
+---------------------------------+---------------------------------+
```

### Dependency Rule
- `domain/` imports **nothing** from `api/`, `adapters/`, `services/`, or external frameworks.
- `services/` depends only on `domain/` entities and port interfaces (`EmbeddingProvider`, `LLMProvider`, `ChunkRepository`, `RerankerProvider`, `EventBus`).
- `adapters/` implements those ports and can be swapped via configuration/DI (e.g., swapping `DeterministicTestEmbedder` in CI for a local sentence-transformer or API embedder in dev/prod).

---

## Tech Stack

- **Backend:** Python 3.12, FastAPI (async), SQLAlchemy (async), Alembic
- **Database & Search:** PostgreSQL + `pgvector` (HNSW) + `tsvector` (GIN) + Reciprocal Rank Fusion
- **Caching & Real-Time:** Redis (Streams for async ingestion, Pub/Sub for WebSockets, query cache)
- **Frontend:** React, TypeScript, Vite
- **Testing, Evals & Infra:** `pytest`, Ruff, `Prometheus`, `k6` load testing, GitHub Actions CI, Docker Compose

---

## Verified Evaluations & Load Benchmarks

### Anti-Spoiler Evaluation Suite (`python -m scripts.run_evals`, 50 cases)
Measured across `32` golden Q&A cases and `18` adversarial future-plot spoiler probes against live PostgreSQL (`pgvector` + `tsvector` + RRF) with `DeterministicFeatureHashEmbedder` and `MockGroundedLLM`:

| Metric | Measured Result |
| :--- | :--- |
| **Spoiler Leakage Rate** | **`0.0%`** (0 leaks / 50 cases) |
| **Recall@5** | **`96.9%`** (`0.96875`) |
| **Mean Reciprocal Rank (MRR)** | **`0.901`** |
| **Citation Grounding Rate** | **`93.8%`** (`0.9375`) |
| **Abstention Accuracy** | **`92.0%`** |
| **Avg End-to-End Query Latency** | **`26.3 ms`** |

### `k6` Load Benchmark (`perf/k6_retrieval.js`, 4-worker `uvicorn`, Docker `pgvector` + Redis)
Executed `15,988` HTTP requests over `47.2s` (`100.00%` of `31,975` checks passed, `0.00%` error rate):

| Scenario | Concurrency | Throughput | Median (`p50`) | `p95` Latency |
| :--- | :--- | :--- | :--- | :--- |
| **Redis-Cached Q&A** (`POST /ask`) | 20 VUs (15s) | **`~678 req/s`** (`10,168` reqs) | **`22.9 ms`** | **`61.6 ms`** |
| **Uncached Hybrid RAG** (`pgvector` + `tsvector` + RRF) | 15 VUs (15s) | **`~165 req/s`** (`2,468` reqs) | **`85.7 ms`** | **`127.5 ms`** |
| **Time-Sliced Character Graph** (`GET /graph`) | 20 VUs (15s) | **`~223 req/s`** (`3,351` reqs) | **`93.6 ms`** | **`162.4 ms`** |

---

## Quick Start (One-Command Full Stack)

Run PostgreSQL (`pgvector`), Redis, FastAPI backend (auto-migrated & seeded with demo titles), async ingestion worker, and the React + TypeScript Nginx UI with a single command:

```bash
docker compose up --build
```

- **Frontend App (Nginx + React):** `http://localhost:3000`
- **FastAPI Docs / OpenAPI:** `http://localhost:8000/docs`
- **Readiness Probe:** `http://localhost:3000/ready`
- **Prometheus Metrics:** `http://localhost:3000/metrics`
- **Cloud / Vercel Deploy:** See [DEPLOY.md](./DEPLOY.md) for deploying `frontend/` on Vercel with a hosted FastAPI container + `pgvector` + Redis.

### Local Development Mode
1. Start backing services: `docker compose up -d postgres redis`
2. Backend (`backend/`): `alembic upgrade head && python -m scripts.seed_demo_data && uvicorn app.main:app --reload`
3. Frontend (`frontend/`): `npm install && npm run dev` (`http://localhost:5173`, proxying `/api` + WebSockets to `:8000`)

---

## Project Status

**Phases 0–8 Complete** — End-to-end full-stack **Spoiled** application featuring spoiler-safe Hybrid RAG (`0.0%` leakage, `96.9%` Recall@5, `678 req/s` cached at `22.9 ms` median), progress-sliced character relationship graph, real-time Redis Pub/Sub WebSocket watch-club rooms, movie timestamp progression, progress-gated Trivia & Quiz cards, `pgvector` + TMDB similar-title discovery, Vercel deployment config ([DEPLOY.md](./DEPLOY.md)), and the minimal `#000000` React + TypeScript UI. See [PLAN.md](./PLAN.md) for the full phased roadmap.
