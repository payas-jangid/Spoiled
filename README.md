# Spoiled

**A progress-gated, spoiler-safe companion and real-time watch-club engine for shows, anime, and books.**

Ever paused halfway through *Dark*, *Attack on Titan*, or *Dune* to look up *"Wait, who is this character again?"*—only for Google autocomplete or a wiki page to spoil the ending? **Spoiled** solves this by enforcing **strict progression boundaries** (`Season / Episode` or `Book / Chapter`) at the database and retrieval layers so future plot events are mathematically invisible until you reach them.

---

## Key Capabilities (Roadmap)

- **Zero-Spoiler Hybrid RAG:** Combines `pgvector` semantic similarity and PostgreSQL `tsvector` full-text search via **Reciprocal Rank Fusion (RRF)**, strictly pre-filtered by `unit_order <= user_progress`.
- **Abstention & Grounded Citations:** Every answer includes clickable episode/chapter citations and explicitly refuses to guess when a fact hasn't happened yet.
- **Progress-Gated Character & Relationship Graph:** Visualizes characters, aliases, and relationships only as they stand *up to your current episode/chapter* (no premature betrayals or secret identities).
- **Spoiler-Safe Watch-Club Rooms:** Real-time WebSocket rooms (scaled with Redis Pub/Sub) where messages are tagged by episode progress and future-episode commentary stays blurred until you unlock it.
- **Incremental Ingestion (`SHA-256`):** Structure-aware chunking with content hashing so re-indexing only embeds modified scenes/chapters.
- **Automated Anti-Spoiler Evals:** Retrieval (`Recall@K`, `MRR`) + adversarial spoiler-leakage test harness targeting **0% future-plot leakage**.

---

## Layered Architecture (Ports & Adapters)

Spoiled is built with strict separation of concerns so new LLM providers, embedders, parsers, or real-time transports can be plugged in without rewriting business logic:

```text
+-------------------------------------------------------------------+
|  Frontend (React + TypeScript + Vite)                             |
|  Progress Picker | Streaming Q&A | Character Graph | Watch Club   |
+---------------------------------+---------------------------------+
                                  | HTTP / SSE / WebSockets
+---------------------------------v---------------------------------+
|  API & Workers Layer (backend/app/api, backend/app/workers)       |
|  Thin FastAPI routers, Pydantic schemas, Auth, Rate Limiting      |
+---------------------------------+---------------------------------+
                                  | calls
+---------------------------------v---------------------------------+
|  Application Services (backend/app/services)                      |
|  IngestionService | RetrievalService | AnswerService              |
|  GraphService     | WatchClubService | EvalService                |
+---------------------------------+---------------------------------+
                                  | depends ONLY on Ports (Protocols)
+---------------------------------v---------------------------------+
|  Domain Core (backend/app/domain)                                 |
|  Entities (ProgressCursor, StoryChunk, EntityEdge) & Port Interfaces|
|  Zero dependencies on FastAPI, SQLAlchemy, Redis, or LLM SDKs     |
+---------------------------------+---------------------------------+
                                  ^ implemented by
+---------------------------------+---------------------------------+
|  Infrastructure Adapters (backend/app/adapters)                   |
|  db/ (Postgres+pgvector+tsvector) | cache/ (Redis Streams/PubSub) |
|  embeddings/ (Local/API/Mock)     | llm/ (API/Local/Mock)         |
|  rerankers/ (NoOp/CrossEncoder)   | ingest/ (SRT/Markdown/JSON)   |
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
- **Testing, Evals & Infra:** `pytest`, Ruff, `k6` load testing, GitHub Actions CI, Docker Compose

---

## Project Status

**Phase 5 (Real-Time Spoiler-Safe Watch-Club Rooms)** complete — `watch_rooms`, `watch_messages`, and `spoiler_reveal_audit` migration (`0003`), `RedisPubSubEventBus`, live WebSocket spoiler masking + progress upgrades, and REST catch-up/reveal endpoints are implemented and tested. Next up: **Phase 6 (Anti-Spoiler Eval Harness, Observability & Load Benchmarks)**. See [PLAN.md](./PLAN.md) for the full phased roadmap.
