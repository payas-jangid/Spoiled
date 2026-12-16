"""Run the 50-case golden Q&A and adversarial anti-spoiler evaluation suite."""

import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.llm.factory import build_llm_provider
from app.adapters.rerankers.factory import build_reranker_provider
from app.config import get_settings
from app.services.evals import EvalService, load_eval_dataset
from app.services.qa import AnswerService
from app.services.retrieval import RetrievalService

GOLDEN_EVAL_PATH = (
    Path(__file__).resolve().parents[1] / "tests" / "evals" / "golden_eval_dataset.json"
)


class NullCacheStore:
    """Uncached CacheStore used during evaluation to measure true pipeline behavior."""

    async def get(self, key: str) -> str | None:
        return None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        return None


async def run_golden_evals() -> None:
    """Execute the golden dataset against PostgreSQL and print summary metrics."""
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
        cases = load_eval_dataset(GOLDEN_EVAL_PATH)
        summary = await eval_service.evaluate(cases, top_k=5)

        summary_dict = asdict(summary)
        failed_cases = [r for r in summary_dict.pop("results") if not r["passed"]]
        print(json.dumps(summary_dict, indent=2))
        if failed_cases:
            print("\nFailed cases:")
            for item in failed_cases:
                print(json.dumps(item))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_golden_evals())
