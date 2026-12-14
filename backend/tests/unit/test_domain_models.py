"""Unit tests for pure domain models and spoiler-boundary invariants."""

from uuid import uuid4

import pytest

from app.domain.errors import InvalidProgressError, SpoilerBoundaryError
from app.domain.models import MediaUnit, ProgressCursor, StoryChunk, compute_content_hash


def test_episode_cursor_ordering_across_seasons() -> None:
    s1_ep10 = ProgressCursor.from_episode(season=1, episode=10)
    s2_ep01 = ProgressCursor.from_episode(season=2, episode=1)

    assert s1_ep10.label == "S01E10"
    assert s2_ep01.label == "S02E01"
    assert s1_ep10 < s2_ep01
    assert s2_ep01.allows(s1_ep10.unit_order) is True
    assert s1_ep10.allows(s2_ep01.unit_order) is False


def test_chapter_cursor_allows_equal_or_earlier_chapters_only() -> None:
    ch5 = ProgressCursor.from_chapter(5)

    assert ch5.label == "Ch. 5"
    assert ch5.allows(1) is True
    assert ch5.allows(5) is True
    assert ch5.allows(6) is False


def test_assert_allows_raises_spoiler_boundary_error_on_future_unit() -> None:
    cursor = ProgressCursor.from_episode(season=1, episode=4)
    future = ProgressCursor.from_episode(season=1, episode=5)

    cursor.assert_allows(cursor.unit_order)
    with pytest.raises(SpoilerBoundaryError):
        cursor.assert_allows(future.unit_order)


@pytest.mark.parametrize(
    ("season", "episode"),
    [(0, 1), (-1, 2), (1, 0), (1, 10_000)],
)
def test_invalid_episode_inputs_raise_error(season: int, episode: int) -> None:
    with pytest.raises(InvalidProgressError):
        ProgressCursor.from_episode(season=season, episode=episode)


@pytest.mark.parametrize("chapter", [0, -5])
def test_invalid_chapter_inputs_raise_error(chapter: int) -> None:
    with pytest.raises(InvalidProgressError):
        ProgressCursor.from_chapter(chapter=chapter)


def test_media_unit_and_story_chunk_reject_invalid_bounds() -> None:
    title_id = uuid4()
    unit_id = uuid4()

    with pytest.raises(InvalidProgressError):
        MediaUnit(title_id=title_id, unit_order=0, label="S00E00")

    with pytest.raises(InvalidProgressError):
        StoryChunk(
            title_id=title_id,
            unit_id=unit_id,
            unit_order=10001,
            unit_label="S01E01",
            chunk_index=-1,
            content="Sample scene",
            content_hash="abc",
        )


def test_compute_content_hash_normalizes_whitespace_and_scopes_to_unit() -> None:
    title_id = uuid4()
    hash_a = compute_content_hash(title_id, 10001, "Jonas   enters\n\tthe cave.")
    hash_b = compute_content_hash(title_id, 10001, "Jonas enters the cave.")
    hash_next_ep = compute_content_hash(title_id, 10002, "Jonas enters the cave.")

    assert hash_a == hash_b
    assert hash_a != hash_next_ep
