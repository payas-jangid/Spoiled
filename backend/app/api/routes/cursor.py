"""Shared progress cursor resolution helper for Q&A and Graph routes."""

from fastapi import HTTPException, status

from app.domain.errors import InvalidProgressError
from app.domain.models import ProgressCursor
from app.domain.ports import TitleRepository


async def resolve_progress_cursor(
    slug: str,
    unit_order: int,
    unit_label: str | None,
    title_repo: TitleRepository,
) -> ProgressCursor:
    """Resolve a validated ProgressCursor for a title slug, raising 404/400 on errors."""
    title = await title_repo.get_title_by_slug(slug)
    if title is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Title '{slug}' not found",
        )

    resolved_label = unit_label
    if not resolved_label:
        units = await title_repo.list_units(title.id)
        matching = next((u for u in units if u.unit_order == unit_order), None)
        resolved_label = matching.label if matching is not None else f"Unit {unit_order}"

    try:
        return ProgressCursor(unit_order=unit_order, label=resolved_label)
    except InvalidProgressError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
