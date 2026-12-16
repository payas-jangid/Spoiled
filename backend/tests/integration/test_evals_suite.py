"""Integration test running the full 50-case anti-spoiler eval suite against Postgres."""

from pathlib import Path

from scripts.run_evals import NullCacheStore
from scripts.seed_demo_data import seed_demo_catalog

from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.llm.factory import build_llm_provider
from app.adapters.rerankers.factory import build_reranker_provider
from app.config import get_settings
from app.services.evals import EvalService, load_eval_dataset
from app.services.qa import AnswerService
from app.services.retrieval import RetrievalService

GOLDEN_DATASET_PATH = (
    Path(__file__).resolve().parents[1] / "evals" / "golden_eval_dataset.json"
)


async def test_golden_50_case_anti_spoiler_suite_zero_leakage() -> None:
    await seed_demo_catalog()

    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    try:
        title_repo = PostgresTitleRepository(session_factory)
        chunk_repo = PostgresChunkRepository(session_factory)
        retrieval = RetrievalService(
            chunk_repo=chunk_repo,
            embedder=build_embedding_provider(settings),
            reranker=build_reranker_provider(settings),
            min_dense_similarity=settings.min_dense_similarity,
        )
        answer_service = AnswerService(
            title_repo=title_repo,
            retrieval=retrieval,
            llm=build_llm_provider(settings),
            cache=NullCacheStore(),
        )
        eval_service = EvalService(
            title_repo=title_repo,
            retrieval=retrieval,
            answer_service=answer_service,
        )
        cases = load_eval_dataset(GOLDEN_DATASET_PATH)
        assert len(cases) == 50

        summary = await eval_service.evaluate(cases, top_k=5)
        assert summary.qa_cases == 32
        assert summary.spoiler_probe_cases == 18
        assert summary.spoiler_leakage_rate == 0.0
        assert summary.recall_at_k >= 0.85
        assert summary.mrr >= 0.75
        assert summary.citation_grounding_rate >= 0.85
    finally:
        await engine.dispose()
