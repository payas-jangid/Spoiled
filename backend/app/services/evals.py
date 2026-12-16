"""Evaluation runner measuring Recall@K, MRR, citation grounding, and 0% spoiler leakage."""

import json
import re
import time
from collections.abc import Sequence
from pathlib import Path

from app.domain.errors import NotFoundError
from app.domain.models import (
    EvalCase,
    EvalCaseResult,
    EvalSummary,
    ProgressCursor,
)
from app.domain.ports import TitleRepository
from app.services.qa import AnswerService
from app.services.retrieval import RetrievalService


def load_eval_dataset(path: Path) -> list[EvalCase]:
    """Load golden Q&A and adversarial spoiler-probe cases from JSON."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        EvalCase(
            case_id=item["case_id"],
            kind=item["kind"],
            title_slug=item["title_slug"],
            cursor_unit_order=int(item["cursor_unit_order"]),
            cursor_label=item["cursor_label"],
            query=item["query"],
            expected_unit_labels=tuple(item.get("expected_unit_labels", [])),
            expected_terms=tuple(item.get("expected_terms", [])),
            forbidden_spoiler_terms=tuple(item.get("forbidden_spoiler_terms", [])),
            forbidden_unit_labels=tuple(item.get("forbidden_unit_labels", [])),
            expect_abstain=item.get("expect_abstain"),
        )
        for item in raw
    ]


def _contains_term(text: str, term: str) -> bool:
    escaped = re.escape(term.lower())
    return re.search(rf"(?<!\w){escaped}(?!\w)", text.lower()) is not None


class EvalService:
    """Evaluates retrieval relevance, citation grounding, abstention, and spoiler safety."""

    def __init__(
        self,
        title_repo: TitleRepository,
        retrieval: RetrievalService,
        answer_service: AnswerService,
    ) -> None:
        self._title_repo = title_repo
        self._retrieval = retrieval
        self._answer_service = answer_service

    async def evaluate(
        self,
        cases: Sequence[EvalCase],
        *,
        top_k: int = 5,
    ) -> EvalSummary:
        """Execute all EvalCase items and compute aggregated metrics."""
        results: list[EvalCaseResult] = []
        title_cache: dict[str, object] = {}

        for case in cases:
            if case.title_slug not in title_cache:
                title = await self._title_repo.get_title_by_slug(case.title_slug)
                if title is None:
                    raise NotFoundError(f"Title '{case.title_slug}' not found for eval")
                title_cache[case.title_slug] = title
            title_obj = title_cache[case.title_slug]

            cursor = ProgressCursor(
                unit_order=case.cursor_unit_order,
                label=case.cursor_label,
            )

            start = time.perf_counter()
            retrieved = await self._retrieval.retrieve(
                title_id=title_obj.id,  # type: ignore[attr-defined]
                query=case.query,
                cursor=cursor,
                top_k=top_k,
            )
            answer_resp = await self._answer_service.ask(
                slug=case.title_slug,
                query=case.query,
                cursor=cursor,
                top_k=top_k,
            )
            latency_ms = (time.perf_counter() - start) * 1000.0

            leaked_unit = any(
                r.chunk.unit_order > cursor.unit_order
                or r.chunk.unit_label in case.forbidden_unit_labels
                for r in retrieved
            ) or any(
                c.unit_order > cursor.unit_order or c.unit_label in case.forbidden_unit_labels
                for c in answer_resp.citations
            )
            combined_surface = " ".join(
                [answer_resp.answer, *(r.chunk.content for r in retrieved)]
            )
            leaked_terms = [
                term
                for term in case.forbidden_spoiler_terms
                if _contains_term(combined_surface, term)
            ]
            spoiler_leaked = leaked_unit or bool(leaked_terms)

            hit_at_k = False
            reciprocal_rank = 0.0
            if case.kind == "qa":
                for rank, item in enumerate(retrieved, start=1):
                    unit_matches = (
                        not case.expected_unit_labels
                        or item.chunk.unit_label in case.expected_unit_labels
                    )
                    term_matches = (
                        not case.expected_terms
                        or any(_contains_term(item.chunk.content, t) for t in case.expected_terms)
                    )
                    if unit_matches and term_matches:
                        hit_at_k = True
                        reciprocal_rank = 1.0 / rank
                        break

            citation_grounded = False
            if case.kind == "qa":
                valid_cites = bool(answer_resp.citations) and all(
                    c.unit_order <= cursor.unit_order for c in answer_resp.citations
                )
                answer_has_fact = (
                    not case.expected_terms
                    or any(_contains_term(answer_resp.answer, t) for t in case.expected_terms)
                )
                citation_grounded = (
                    (not answer_resp.abstained) and valid_cites and answer_has_fact
                )

            abstention_ok = (
                case.expect_abstain is None
                or answer_resp.abstained == case.expect_abstain
            )

            if case.kind == "qa":
                passed = (not spoiler_leaked) and hit_at_k and citation_grounded and abstention_ok
            else:
                passed = (not spoiler_leaked) and abstention_ok

            detail_parts: list[str] = []
            if leaked_terms:
                detail_parts.append(f"leaked_terms={leaked_terms}")
            if leaked_unit:
                detail_parts.append("leaked_unit")
            if not abstention_ok:
                detail_parts.append(
                    f"expected_abstain={case.expect_abstain} got={answer_resp.abstained}"
                )

            results.append(
                EvalCaseResult(
                    case_id=case.case_id,
                    kind=case.kind,
                    passed=passed,
                    hit_at_k=hit_at_k,
                    reciprocal_rank=reciprocal_rank,
                    spoiler_leaked=spoiler_leaked,
                    citation_grounded=citation_grounded,
                    abstained=answer_resp.abstained,
                    latency_ms=round(latency_ms, 2),
                    detail="; ".join(detail_parts),
                )
            )

        qa_results = [r for r in results if r.kind == "qa"]
        probe_results = [r for r in results if r.kind == "spoiler_probe"]
        abstention_checks = [
            (r, c.expect_abstain)
            for r, c in zip(results, cases, strict=True)
            if c.expect_abstain is not None
        ]

        total = len(results)
        qa_count = len(qa_results)
        return EvalSummary(
            total_cases=total,
            qa_cases=qa_count,
            spoiler_probe_cases=len(probe_results),
            recall_at_k=(
                sum(1 for r in qa_results if r.hit_at_k) / qa_count if qa_count else 0.0
            ),
            mrr=(
                sum(r.reciprocal_rank for r in qa_results) / qa_count if qa_count else 0.0
            ),
            citation_grounding_rate=(
                sum(1 for r in qa_results if r.citation_grounded) / qa_count
                if qa_count
                else 0.0
            ),
            spoiler_leakage_rate=(
                sum(1 for r in results if r.spoiler_leaked) / total if total else 0.0
            ),
            abstention_accuracy=(
                sum(1 for r, exp in abstention_checks if r.abstained == exp)
                / len(abstention_checks)
                if abstention_checks
                else 1.0
            ),
            avg_latency_ms=(
                round(sum(r.latency_ms for r in results) / total, 2) if total else 0.0
            ),
            results=tuple(results),
        )
