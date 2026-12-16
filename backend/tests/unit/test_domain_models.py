"""Unit tests for pure domain models and spoiler-boundary invariants."""

from uuid import uuid4

import pytest

from app.domain.errors import InvalidProgressError, SpoilerBoundaryError
from app.domain.models import (
    MediaUnit,
    ProgressCursor,
    StoryChunk,
    StoryTrivia,
    TriviaCategory,
    compute_content_hash,
)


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


def test_movie_timestamp_cursor_formats_hms_and_orders_monotonically() -> None:
    m15 = ProgressCursor.from_timestamp(15)
    m78 = ProgressCursor.from_timestamp(78)

    assert m15.label == "00:15:00"
    assert m78.label == "01:18:00"
    assert m15 < m78
    assert m78.allows(15) is True
    assert m15.allows(78) is False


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


@pytest.mark.parametrize("minutes", [0, -10])
def test_invalid_timestamp_inputs_raise_error(minutes: int) -> None:
    with pytest.raises(InvalidProgressError):
        ProgressCursor.from_timestamp(minutes=minutes)


def test_story_trivia_visibility_and_invariants() -> None:
    title_id = uuid4()
    trivia = StoryTrivia(
        title_id=title_id,
        category=TriviaCategory.EASTER_EGG,
        prompt="Why 04:17?",
        fact="Nod to archive page 417.",
        revealed_at_unit_order=15,
        revealed_unit_label="00:15:00",
    )
    assert trivia.is_visible_at(14) is False
    assert trivia.is_visible_at(15) is True

    with pytest.raises(InvalidProgressError):
        StoryTrivia(
            title_id=title_id,
            category=TriviaCategory.QUIZ,
            prompt="  ",
            fact="Answer",
            revealed_at_unit_order=1,
            revealed_unit_label="00:01:00",
        )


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
