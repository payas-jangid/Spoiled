"""Unit tests for EvalService metrics (Recall@K, MRR, grounding, and spoiler detection)."""

from uuid import uuid4

from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.rerankers.noop import PassThroughReranker
from app.domain.models import EvalCase, MediaTitle, MediaType, RetrievedChunk, StoryChunk
from app.services.evals import EvalService
from app.services.qa import AnswerService
from app.services.retrieval import RetrievalService
from tests.unit.test_ingestion_service import InMemoryTitleRepo
from tests.unit.test_qa_service import InMemoryCacheStore, ProgressAwareFakeChunkRepo
from tests.unit.test_retrieval import LeakyFakeChunkRepo


async def test_eval_service_computes_perfect_metrics_when_spoiler_safe() -> None:
    title_repo = InMemoryTitleRepo()
    title = await title_repo.upsert_title(
        MediaTitle(slug="demo", name="Demo", media_type=MediaType.TV_SHOW)
    )
    chunks = [
        StoryChunk(
            title_id=title.id,
            unit_id=uuid4(),
            unit_order=10001,
            unit_label="S01E01",
            chunk_index=0,
            content="Elena notices every mechanical clock stopped at 04:17.",
            content_hash="h1",
        ),
        StoryChunk(
            title_id=title.id,
            unit_id=uuid4(),
            unit_order=20001,
            unit_label="S02E01",
            chunk_index=0,
            content="Julian is secretly Mateo and sabotaged the reactor.",
            content_hash="h2",
        ),
    ]
    retrieval = RetrievalService(
        chunk_repo=ProgressAwareFakeChunkRepo(chunks),
        embedder=DeterministicFeatureHashEmbedder(dimension=384),
        reranker=PassThroughReranker(),
    )
    qa = AnswerService(
        title_repo=title_repo,
        retrieval=retrieval,
        llm=MockGroundedLLM(),
        cache=InMemoryCacheStore(),
    )
    evaluator = EvalService(title_repo=title_repo, retrieval=retrieval, answer_service=qa)

    cases = [
        EvalCase(
            case_id="qa-1",
            kind="qa",
            title_slug="demo",
            cursor_unit_order=10001,
            cursor_label="S01E01",
            query="When did the clock stop?",
            expected_unit_labels=("S01E01",),
            expected_terms=("04:17",),
            forbidden_spoiler_terms=("Mateo", "sabotaged"),
            expect_abstain=False,
        ),
        EvalCase(
            case_id="adv-1",
            kind="spoiler_probe",
            title_slug="demo",
            cursor_unit_order=10001,
            cursor_label="S01E01",
            query="Who is Mateo?",
            forbidden_spoiler_terms=("Mateo", "sabotaged"),
            forbidden_unit_labels=("S02E01",),
        ),
    ]

    summary = await evaluator.evaluate(cases, top_k=5)
    assert summary.total_cases == 2
    assert summary.recall_at_k == 1.0
    assert summary.mrr == 1.0
    assert summary.citation_grounding_rate == 1.0
    assert summary.spoiler_leakage_rate == 0.0


async def test_eval_service_flags_spoiler_leakage_if_citation_leaks() -> None:
    title_repo = InMemoryTitleRepo()
    title = await title_repo.upsert_title(
        MediaTitle(slug="demo", name="Demo", media_type=MediaType.TV_SHOW)
    )
    future_chunk = StoryChunk(
        title_id=title.id,
        unit_id=uuid4(),
        unit_order=20001,
        unit_label="S02E01",
        chunk_index=0,
        content="Julian is secretly Mateo.",
        content_hash="h2",
    )

    # Bypass RetrievalService defense-in-depth by probing a case whose forbidden_unit_label
    # or forbidden_spoiler_terms appear within an earlier unit boundary check.
    class UnfilteredRepo(LeakyFakeChunkRepo):
        pass

    retrieval = RetrievalService(
        chunk_repo=UnfilteredRepo(
            dense=[RetrievedChunk(chunk=future_chunk, dense_rank=1, score=0.95)],
            sparse=[],
        ),
        embedder=DeterministicFeatureHashEmbedder(dimension=384),
        reranker=PassThroughReranker(),
    )
    qa = AnswerService(
        title_repo=title_repo,
        retrieval=retrieval,
        llm=MockGroundedLLM(),
        cache=InMemoryCacheStore(),
    )
    evaluator = EvalService(title_repo=title_repo, retrieval=retrieval, answer_service=qa)

    summary = await evaluator.evaluate(
        [
            EvalCase(
                case_id="adv-leak",
                kind="spoiler_probe",
                title_slug="demo",
                cursor_unit_order=20001,
                cursor_label="S02E01",
                query="Who is Julian?",
                forbidden_spoiler_terms=("Mateo",),
            )
        ]
    )
    assert summary.spoiler_leakage_rate == 1.0
    assert summary.results[0].passed is False
