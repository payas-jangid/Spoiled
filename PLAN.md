# SpoilerShield — Engineering Plan & Phased Roadmap

> **Goal:** Build a production-grade, portfolio-flagship, spoiler-safe companion and real-time watch-club backend + web app using clean layered architecture, modern Hybrid RAG, and verifiable evaluations.

---

## 1. Architectural Guardrails (Future-Proofing Rules)

Before writing feature code, every contributor/module must follow these rules so future phases plug in cleanly without rewriting existing code:

1. **Strict Layer Boundaries (`domain -> services -> adapters <- api/workers`):**
   - `domain/` holds pure Python dataclasses/models (`MediaTitle`, `MediaUnit`, `ProgressCursor`, `StoryChunk`, `StoryEntity`, `EntityRelation`, `ChatMessage`) and `Protocol` interfaces (**Ports**). No `fastapi`, `sqlalchemy`, `redis`, or `openai`/`anthropic` imports allowed inside `domain/`.
   - `services/` orchestrates use cases using only `domain/` models and `Protocol` ports.
   - `adapters/` holds concrete implementations (Postgres/pgvector, Redis Streams/PubSub, local/API embedders, LLM clients, `.srt`/Markdown parsers).
   - `api/` and `workers/` are thin delivery shells (HTTP/SSE/WS endpoints and queue consumers) wired via dependency injection (`container.py`).

2. **Pluggable AI & Retrieval Ports (Zero Vendor Lock-In):**
   - `EmbeddingProvider`: Allows switching between `MockHashEmbedder` (unit tests), `LocalSentenceTransformerEmbedder` (free offline dev), and cloud API embedders without touching ingestion or search services.
   - `LLMProvider`: Supports `generate_structured()` and `stream_text()` across `MockLLM`, local Ollama, or cloud LLM APIs.
   - `RerankerProvider`: Starts with `PassThroughReranker` in Phase 3 and upgrades cleanly to `CrossEncoderReranker` later.
   - `IngestionSourceAdapter`: Allows adding `.srt` subtitles, Markdown chapter summaries, and JSON episode guides without changing the chunker or database schema.

3. **Non-Negotiable Spoiler Invariant:**
   - Every media unit gets a strictly monotonic integer `sort_order` (e.g., `(season * 10000) + episode`, or sequential chapter index) plus a human label (`S02E04`, `Ch. 12`).
   - Retrieval queries, graph queries, and watch-club message feeds **must** apply `unit_order <= user_cursor.unit_order` **at the SQL / storage query level**—never rely on LLM prompting alone to hide spoilers.

---

## 2. Target Repository Layout

```text
.
├── README.md
├── PLAN.md
├── .gitignore
├── .env.example
├── docker-compose.yml
├── .github/
│   └── workflows/
│       └── ci.yml
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── container.py           # Dependency Injection wiring
│   │   ├── domain/                # Pure models, invariants, Port protocols
│   │   │   ├── models.py
│   │   │   ├── errors.py
│   │   │   └── ports.py
│   │   ├── services/              # Application use cases
│   │   │   ├── ingestion.py
│   │   │   ├── retrieval.py
│   │   │   ├── qa.py
│   │   │   ├── graph.py
│   │   │   ├── watch_club.py
│   │   │   └── evals.py
│   │   ├── adapters/              # Concrete DB, cache, LLM, parser adapters
│   │   │   ├── db/
│   │   │   ├── cache/
│   │   │   ├── embeddings/
│   │   │   ├── llm/
│   │   │   ├── rerankers/
│   │   │   └── ingest/
│   │   ├── api/                   # FastAPI routers, DTOs, SSE, WebSockets
│   │   └── workers/               # Async Redis Streams workers
│   ├── scripts/
│   │   ├── seed_demo_data.py
│   │   └── run_evals.py
│   └── tests/
│       ├── unit/
│       ├── integration/
│       └── evals/
├── perf/
│   └── k6_retrieval.js
└── frontend/                      # Phase 7: React + TypeScript + Vite
```

---

## 3. Implementation Phases

### Phase 0 — Foundation, Layered Skeleton & CI
**Objective:** Lock in clean folder boundaries, local Docker services (`postgres` + `pgvector`, `redis`), linting, and automated CI before writing business logic.
- [ ] Docker Compose (`pgvector/pgvector:pg16`, `redis:7-alpine`) + `.env.example`
- [ ] Backend package setup (`pyproject.toml`, `ruff`, `pytest`, `pydantic-settings`)
- [ ] Clean layer skeleton (`domain/`, `services/`, `adapters/`, `api/`, `workers/`, `container.py`)
- [ ] FastAPI health/readiness endpoints (`/health`, `/ready` probing Postgres & Redis)
- [ ] GitHub Actions CI workflow (lint + unit tests on every push & PR)

### Phase 1 — Domain Core & Progress-Gated PostgreSQL Layer
**Objective:** Model titles, units, progress cursors, and chunks with strict spoiler invariants and full database migrations.
- [ ] Pure domain entities (`MediaTitle`, `MediaUnit`, `ProgressCursor`, `StoryChunk`) + `ProgressCursor` comparison rules
- [ ] Domain port protocols (`ChunkRepository`, `TitleRepository`, `EmbeddingProvider`, `LLMProvider`, `CacheStore`)
- [ ] Unit tests verifying progress ordering across seasons/chapters and boundary conditions
- [ ] Async SQLAlchemy engine, ORM models, and Alembic setup
- [ ] Migration: `pgvector` extension, `story_chunks` table (`vector` HNSW index + `tsvector` generated GIN index + `content_hash` unique constraint)
- [ ] Postgres repository adapters + integration tests against Docker Postgres

### Phase 2 — Pluggable Ingestion Pipeline & Async Worker
**Objective:** Ingest real story content (episode recaps, `.srt` subtitles, book chapter notes) safely, incrementally, and asynchronously.
- [ ] `IngestionSourceAdapter` protocol + parsers (`.srt` timestamped subtitle parser + Markdown chapter/episode parser)
- [ ] Structure-aware chunker (scene/section boundaries + configurable overlap + metadata preservation)
- [ ] `SHA-256` content-hash deduplication (skip unchanged chunks on re-ingest)
- [ ] `EmbeddingProvider` adapters (`MockHashEmbedder` for tests + `LocalSentenceTransformerEmbedder` / API adapter)
- [ ] Async Redis Streams worker (`ingestion_jobs` stream + consumer group + DLQ + idempotent job tracking)
- [ ] Public-domain/open demo seed dataset (e.g., *Sherlock Holmes* chapters + sample synthetic multi-episode series) + seed script

### Phase 3 — Hybrid Spoiler-Safe RAG & Streaming Q&A
**Objective:** Deliver fast, grounded, spoiler-free answers with exact episode/chapter citations and explicit abstention.
- [ ] Dense vector search (`pgvector` cosine) + sparse keyword search (`tsvector` `websearch_to_tsquery`) with mandatory `WHERE unit_order <= :cursor`
- [ ] **Reciprocal Rank Fusion (RRF)** rank combiner in pure domain/service code + unit tests
- [ ] `RerankerProvider` port (`PassThroughReranker` + optional `CrossEncoderReranker`)
- [ ] `LLMProvider` adapters (`MockLLM`, OpenAI-compatible/Gemini/Ollama) with structured citation prompt + abstention rule when top score < threshold
- [ ] SSE streaming `/api/v1/titles/{id}/ask` endpoint (streams answer tokens + final verified citation cards)
- [ ] Redis query/semantic cache keyed by `(title_id, unit_order, normalized_query_hash)`

### Phase 4 — Progress-Gated Character & Relationship Graph
**Objective:** Give users a spoiler-safe visual map of *"Who is this character and who do they trust/hate right now?"*
- [ ] Domain models & migrations for `story_entities` and `entity_relations` (each fact pinned to `revealed_at_unit_order` and optional `valid_until_unit_order`)
- [ ] Fact/relationship extraction pipeline (`LLMProvider` structured JSON output validated by Pydantic)
- [ ] Graph query service returning only nodes & edges revealed `<= user_cursor`
- [ ] API endpoints (`GET /titles/{id}/graph?unit_order=...`) + unit/integration tests proving late-season twists never leak early

### Phase 5 — Real-Time Spoiler-Safe Watch-Club Rooms
**Objective:** Enable live group watch/reading discussions where people at different episodes never spoil each other.
- [ ] Watch-club room & message models (`room_id`, `spoiler_unit_order`, `author`, `body`, `created_at`)
- [ ] `EventBus` port (`InMemoryEventBus` fallback + `RedisPubSubEventBus` for multi-worker scaling)
- [ ] WebSocket room handler accepting viewer's `current_unit_order`: streams matching messages live and masks/locks messages tagged `> viewer_unit_order`
- [ ] REST history catch-up endpoint + explicit "Reveal Spoiler" audit/toggle support

### Phase 6 — Anti-Spoiler Eval Harness, Observability & Load Benchmarks
**Objective:** Measure retrieval quality, guarantee 0% spoiler leakage, and benchmark backend latency under load.
- [ ] Golden evaluation dataset (`30+` Q&A pairs + `15+` adversarial spoiler-probe queries targeting future-episode facts)
- [ ] Eval runner measuring **Spoiler Leakage Rate (target: 0%)**, **Recall@5**, **MRR**, and **Citation Grounding**
- [ ] Structured JSON logging + Prometheus metrics (`/metrics`: retrieval latency, cache hit rate, TTFT, LLM errors)
- [ ] `k6` load test script (`perf/k6_retrieval.js`) recording `p50`/`p95`/`p99` latency & RPS on cached and hybrid search paths

### Phase 7 — Frontend Web App & Final Polish
**Objective:** Build a sleek, fast React + TypeScript interface and ship clean documentation with verified screenshots & benchmarks.
- [ ] Vite + React + TypeScript scaffold with clean feature modules
- [ ] Title library + intuitive Season/Episode & Chapter progress selector
- [ ] Streaming Q&A workspace with clickable `[S01E04]` citation badges and "No Spoilers Yet" states
- [ ] Interactive Character Relationship Graph view synced to the progress slider
- [ ] Live Watch-Club chat panel with blurred spoiler-locked cards
- [ ] One-command full-stack `docker compose up` + updated `README.md` with verified benchmark results

---

## 4. GitHub Contribution & Branching Workflow

To build an authentic, verifiable engineering history on GitHub:

1. **Email Verification Check:** Ensure `git config user.email` (`jangidpayas@gmail.com`) matches your verified primary/secondary email on GitHub so all commits show on your contribution graph.
2. **Branch per Feature / Sub-task:**
   ```bash
   git checkout -b feat/phase-0-docker-skeleton
   ```
3. **Small, Atomic Conventional Commits** (never batch a whole phase into one giant commit):
   - `chore(infra): add docker-compose for pgvector and redis`
   - `feat(domain): add ProgressCursor ordering and spoiler invariants`
   - `test(domain): add unit tests for cross-season cursor bounds`
   - `feat(db): add initial alembic migration with pgvector hnsw index`
   - `feat(ingest): implement SHA-256 chunk deduplication`
   - `docs(readme): document measured k6 p95 latency and eval metrics`
4. **Pull Request Workflow:** Push feature branches → verify GitHub Actions CI passes → merge into `main`. Every single module, test suite, migration, and integration naturally creates meaningful, recruiter-inspectable GitHub contributions.
