# Spoiled — Engineering Plan & Phased Roadmap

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
│   ├── Dockerfile
│   ├── entrypoint.sh
│   ├── scripts/
│   │   ├── seed_demo_data.py
│   │   └── run_evals.py
│   └── tests/
│       ├── unit/
│       ├── integration/
│       └── evals/
├── perf/
│   └── k6_retrieval.js
└── frontend/                      # Phase 7: React + TypeScript + Vite + Nginx
    ├── Dockerfile
    ├── nginx.conf
    └── src/
        ├── api/                   # REST, SSE streaming & WebSocket clients
        ├── components/            # Collapsible Sidebar, ProgressHeader, Icons
        ├── features/              # qa/, graph/, watch-club/, ingest/
        ├── styles/                # Minimal #000000 + Geist theme
        └── types/                 # Shared TypeScript API DTOs
```

---

## 3. Implementation Phases

### Phase 0 — Foundation, Layered Skeleton & CI
**Objective:** Lock in clean folder boundaries, local Docker services (`postgres` + `pgvector`, `redis`), linting, and automated CI before writing business logic.
- [x] Docker Compose (`pgvector/pgvector:pg16`, `redis:7-alpine`) + `.env.example`
- [x] Backend package setup (`pyproject.toml`, `ruff`, `pytest`, `pydantic-settings`)
- [x] Clean layer skeleton (`domain/`, `services/`, `adapters/`, `api/`, `workers/`, `container.py`)
- [x] FastAPI health/readiness endpoints (`/health`, `/ready` probing Postgres & Redis)
- [x] GitHub Actions CI workflow (lint + unit tests on every push & PR)

### Phase 1 — Domain Core & Progress-Gated PostgreSQL Layer
**Objective:** Model titles, units, progress cursors, and chunks with strict spoiler invariants and full database migrations.
- [x] Pure domain entities (`MediaTitle`, `MediaUnit`, `ProgressCursor`, `StoryChunk`) + `ProgressCursor` comparison rules
- [x] Domain port protocols (`ChunkRepository`, `TitleRepository`, `EmbeddingProvider`, `LLMProvider`, `CacheStore`)
- [x] Unit tests verifying progress ordering across seasons/chapters and boundary conditions
- [x] Async SQLAlchemy engine, ORM models, and Alembic setup
- [x] Migration: `pgvector` extension, `story_chunks` table (`vector` HNSW index + `tsvector` generated GIN index + `content_hash` unique constraint)
- [x] Postgres repository adapters + integration tests against Docker Postgres

### Phase 2 — Pluggable Ingestion Pipeline & Async Worker
**Objective:** Ingest real story content (episode recaps, `.srt` subtitles, book chapter notes) safely, incrementally, and asynchronously.
- [x] `IngestionSourceAdapter` protocol + parsers (`.srt` timestamped subtitle parser + Markdown chapter/episode parser)
- [x] Structure-aware chunker (scene/section boundaries + configurable overlap + metadata preservation)
- [x] `SHA-256` content-hash deduplication (skip unchanged chunks on re-ingest)
- [x] `EmbeddingProvider` adapters (`MockHashEmbedder` for tests + `LocalSentenceTransformerEmbedder` / API adapter)
- [x] Async Redis Streams worker (`ingestion_jobs` stream + consumer group + DLQ + idempotent job tracking)
- [x] Public-domain/open demo seed dataset (e.g., *Sherlock Holmes* chapters + sample synthetic multi-episode series) + seed script

### Phase 3 — Hybrid Spoiler-Safe RAG & Streaming Q&A
**Objective:** Deliver fast, grounded, spoiler-free answers with exact episode/chapter citations and explicit abstention.
- [x] Dense vector search (`pgvector` cosine) + sparse keyword search (`tsvector` `websearch_to_tsquery`) with mandatory `WHERE unit_order <= :cursor`
- [x] **Reciprocal Rank Fusion (RRF)** rank combiner in pure domain/service code + unit tests
- [x] `RerankerProvider` port (`PassThroughReranker` + optional `CrossEncoderReranker`)
- [x] `LLMProvider` adapters (`MockLLM`, OpenAI-compatible/Gemini/Ollama) with structured citation prompt + abstention rule when top score < threshold
- [x] SSE streaming `/api/v1/titles/{slug}/ask` endpoint (streams answer tokens + final verified citation cards)
- [x] Redis query/semantic cache keyed by `(title_id, unit_order, normalized_query_hash)`

### Phase 4 — Progress-Gated Character & Relationship Graph
**Objective:** Give users a spoiler-safe visual map of *"Who is this character and who do they trust/hate right now?"*
- [x] Domain models & migrations for `story_entities` and `entity_relations` (each fact pinned to `revealed_at_unit_order` and optional `valid_until_unit_order`)
- [x] Fact/relationship extraction pipeline (`LLMProvider` structured JSON output validated by Pydantic)
- [x] Graph query service returning only nodes & edges revealed `<= user_cursor`
- [x] API endpoints (`GET /titles/{slug}/graph?unit_order=...`) + unit/integration tests proving late-season twists never leak early

### Phase 5 — Real-Time Spoiler-Safe Watch-Club Rooms
**Objective:** Enable live group watch/reading discussions where people at different episodes never spoil each other.
- [x] Watch-club room & message models (`room_id`, `spoiler_unit_order`, `author`, `body`, `created_at`)
- [x] `EventBus` port (`InMemoryEventBus` fallback + `RedisPubSubEventBus` for multi-worker scaling)
- [x] WebSocket room handler accepting viewer's `current_unit_order`: streams matching messages live and masks/locks messages tagged `> viewer_unit_order`
- [x] REST history catch-up endpoint + explicit "Reveal Spoiler" audit/toggle support

### Phase 6 — Anti-Spoiler Eval Harness, Observability & Load Benchmarks
**Objective:** Measure retrieval quality, guarantee 0% spoiler leakage, and benchmark backend latency under load.
- [x] Golden evaluation dataset (`32` Q&A pairs + `18` adversarial spoiler-probe queries targeting future-episode facts)
- [x] Eval runner measuring **Spoiler Leakage Rate (`0.0%`)**, **Recall@5 (`96.9%`)**, **MRR (`0.901`)**, and **Citation Grounding (`93.8%`)**
- [x] Structured JSON logging + Prometheus metrics (`/metrics`: retrieval latency, cache hit rate, TTFT, LLM errors)
- [x] `k6` load test script (`perf/k6_retrieval.js`) recording `p50`/`p95` latency & RPS on cached (`678 req/s`, `22.9ms` med) and hybrid search (`165 req/s`, `127.5ms` p95) paths

### Phase 7 — Frontend Web App & Final Polish
**Objective:** Build a sleek, fast React + TypeScript interface and ship clean documentation with verified screenshots & benchmarks.
- [x] Vite + React + TypeScript scaffold with clean feature modules
- [x] Collapsible sidebar navigation shell (`Sidebar`, `ProgressHeader`) + Season/Episode & Chapter progress selector
- [x] Streaming Q&A workspace with clickable `[S01E04]` citation badges and "No Spoilers Yet" states
- [x] Interactive Character Relationship Graph view synced to the progress slider
- [x] Live Watch-Club chat panel with blurred spoiler-locked cards
- [x] Minimal `#000000` palette, `Geist` typography, bespoke SVG icons, full-stack `docker compose up`, and updated `README.md`

### Phase 8 — Movies, Progress-Gated Trivia, Recommendations & Vercel Deploy
**Objective:** Expand Spoiled to movies, interactive spoiler-safe trivia, `pgvector` similarity recommendations, and live cloud hosting.
- [x] Add `movie` media format with runtime timestamp/checkpoint progress cursors (`00:15:00`, `00:42:00`, `01:18:00`)
- [x] Progress-gated **Trivia & Easter Eggs** engine (`StoryTrivia` domain model, Alembic `0004` migration, `TriviaService`, UI view + quiz/submission)
- [x] **"Similar Titles You Might Like"** powered by spoiler-free `pgvector` theme embeddings + optional TMDB metadata adapter & discovery search
- [x] Production cloud & **Vercel** deployment config (`VITE_API_BASE_URL` / `VITE_WS_BASE_URL`, `frontend/vercel.json`, [DEPLOY.md](./DEPLOY.md))

### Phase 9 — Title Posters & Cover Artwork
**Objective:** Render 2:3 movie, series, anime, and book cover artwork across the sidebar, active header, recommendations, and ingestion flow.
- [x] Persist nullable `poster_url` across `MediaTitle`, `MediaTitleORM`, Alembic `0005_title_posters`, and `PostgresTitleRepository` (preserving existing artwork on unit re-ingest)
- [x] Expose `poster_url` in `GET /titles`, `POST /titles/{slug}/ingest`, `PATCH /titles/{slug}/poster`, and TMDB/curated recommendation adapters
- [x] Build `<PosterThumb />` with automatic typographic monogram fallback and minimal editorial SVG artwork for seeded/curated titles
- [x] Render crisp cover art in `Sidebar`, `ProgressHeader`, `SimilarTitlesPanel` (preserving posters on catalog import), and `IngestModal`

### Phase 10 — Sidebar Backdrop Banners, StoryHero & Character Portraits
**Objective:** Make artwork cinematic and surface progress-gated characters with portraits right inside each story overview and graph.
- [x] Add nullable `image_url` to `StoryEntity`, `ExtractedEntity`, `StoryEntityORM`, Alembic `0006_entity_images`, `PostgresGraphRepository` (preserving existing portraits via `coalesce`), and `EntityNodeDTO`
- [x] Generate 14 bespoke minimalist SVG character portraits in `frontend/public/characters/` and seed them in `sample_graph.json`
- [x] Replace compact sidebar rows with translucent poster backdrop banner cards (`.story-banner`) + dark gradient scrim for high text contrast
- [x] Replace compact header with `StoryHero` displaying a large `168×252px` `2:3` poster, full untruncated description, integrated progress controls, and clickable **Characters introduced so far** portrait strip
- [x] Upgrade `CharacterGraphPanel` with circular SVG portrait nodes, Inspector portrait avatar, and a **Characters Introduced So Far** portrait card grid

### Phase 11 — Mobile-First Responsive Interface
**Objective:** Make every Spoiled flow comfortable, readable, and thumb-friendly on phones (`375px–430px`) and tablets (`768px`).
- [x] Add `MobileTopBar` (menu drawer button, active story title, quick `+`) and fixed `MobileBottomNav` (`Ask`, `Graph`, `Club`, `Trivia`, `Similar`) with safe-area padding
- [x] Turn `Sidebar` into a smooth slide-over mobile drawer with backdrop, close button, `Escape` support, and full poster banner cards
- [x] Reflow `StoryHero` into a compact side-by-side header with full-width progress controls and horizontally scrollable character strip
- [x] Polish grids, responsive SVG graph aspect ratio, Watch-Club height, `16px` iOS-safe inputs, and bottom-sheet `IngestModal`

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
