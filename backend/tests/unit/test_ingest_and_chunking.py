"""Unit tests for SRT/Markdown parsers and structure-aware chunking."""

import pytest

from app.adapters.ingest.markdown import MarkdownSectionParser
from app.adapters.ingest.srt import SrtSubtitleParser
from app.domain.errors import InvalidProgressError
from app.domain.models import ParsedSegment
from app.services.chunking import StructureAwareChunker


def test_srt_parser_strips_markup_and_groups_by_scene_gap() -> None:
    srt_text = """1
00:00:01,000 --> 00:00:03,500
<i>Where did Jonas go?</i>

2
00:00:04,000 --> 00:00:06,200
He went into the forest.

3
00:00:45,000 --> 00:00:48,000
Wait—the cave door is open.
"""
    parser = SrtSubtitleParser(scene_gap_seconds=15.0)
    segments = parser.parse(srt_text)

    assert len(segments) == 2
    assert segments[0].source_type == "srt"
    assert segments[0].scene_ref == "00:00:01-00:00:06"
    assert segments[0].text == "Where did Jonas go? He went into the forest."
    assert segments[1].scene_ref == "00:00:45-00:00:48"
    assert segments[1].text == "Wait—the cave door is open."


def test_markdown_parser_preserves_heading_breadcrumbs() -> None:
    md_text = """# Chapter 1: Mr. Sherlock Holmes

We met at St. Bartholomew's Hospital.

## The Baker Street Rooms

Holmes examined the walking stick carefully.

# Chapter 2: The Science of Deduction

A telegram arrived from Scotland Yard.
"""
    parser = MarkdownSectionParser(source_type="chapter")
    segments = parser.parse(md_text)

    assert len(segments) == 3
    assert segments[0].scene_ref == "Chapter 1: Mr. Sherlock Holmes"
    assert segments[1].scene_ref == "Chapter 1: Mr. Sherlock Holmes > The Baker Street Rooms"
    assert segments[2].scene_ref == "Chapter 2: The Science of Deduction"
    assert all(seg.source_type == "chapter" for seg in segments)


def test_chunker_never_merges_across_scene_boundaries_and_keeps_overlap() -> None:
    seg_a = ParsedSegment(
        text="Sentence one introduces the town. " * 6,
        source_type="markdown",
        scene_ref="Scene 1",
    )
    seg_b = ParsedSegment(
        text="Scene two happens elsewhere completely.",
        source_type="markdown",
        scene_ref="Scene 2",
    )

    chunker = StructureAwareChunker(max_chars=110, overlap_chars=25)
    drafts = chunker.chunk([seg_a, seg_b])

    assert [d.chunk_index for d in drafts] == list(range(len(drafts)))
    scene_1_chunks = [d for d in drafts if d.scene_ref == "Scene 1"]
    scene_2_chunks = [d for d in drafts if d.scene_ref == "Scene 2"]

    assert len(scene_1_chunks) >= 2
    assert len(scene_2_chunks) == 1
    assert scene_2_chunks[0].content == "Scene two happens elsewhere completely."
    assert all(len(d.content) <= 110 for d in drafts)


def test_chunker_validates_bounds() -> None:
    with pytest.raises(InvalidProgressError):
        StructureAwareChunker(max_chars=20, overlap_chars=5)
    with pytest.raises(InvalidProgressError):
        StructureAwareChunker(max_chars=100, overlap_chars=100)
