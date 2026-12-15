"""Structure-aware text chunker preserving scene and section boundaries."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.errors import InvalidProgressError
from app.domain.models import ParsedSegment


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    """Unsaved chunk produced by splitting ParsedSegments."""

    chunk_index: int
    content: str
    source_type: str
    scene_ref: str | None = None


def _split_long_text(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split text exceeding max_chars along paragraph, sentence, or word bounds."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total = len(cleaned)

    while start < total:
        end = min(total, start + max_chars)
        if end < total:
            # Prefer paragraph, then sentence, then whitespace boundaries.
            split_pos = -1
            min_boundary = start + (max_chars // 2)
            for sep in ("\n\n", ". ", "! ", "? ", "\n", " "):
                candidate = cleaned.rfind(sep, min_boundary, end)
                if candidate != -1:
                    split_pos = candidate + (len(sep) if sep.strip() else 0)
                    break
            if split_pos > start:
                end = split_pos

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total:
            break

        next_start = max(start + 1, end - overlap_chars)
        # Snap overlap start forward to a clean word boundary if inside a word.
        if next_start > 0 and next_start < total and not cleaned[next_start - 1].isspace():
            space_after = cleaned.find(" ", next_start, end)
            if space_after != -1:
                next_start = space_after + 1
        start = next_start

    return chunks


class StructureAwareChunker:
    """Splits ParsedSegments into bounded chunks without crossing scene boundaries."""

    def __init__(self, max_chars: int = 800, overlap_chars: int = 120) -> None:
        if max_chars < 50:
            raise InvalidProgressError("max_chars must be >= 50")
        if overlap_chars < 0 or overlap_chars >= max_chars:
            raise InvalidProgressError("overlap_chars must satisfy 0 <= overlap_chars < max_chars")
        self._max_chars = max_chars
        self._overlap_chars = overlap_chars

    def chunk(self, segments: Sequence[ParsedSegment]) -> list[ChunkDraft]:
        """Chunk each segment independently so scene_ref boundaries never bleed."""
        drafts: list[ChunkDraft] = []
        next_index = 0

        for segment in segments:
            pieces = _split_long_text(
                segment.text,
                max_chars=self._max_chars,
                overlap_chars=self._overlap_chars,
            )
            for piece in pieces:
                drafts.append(
                    ChunkDraft(
                        chunk_index=next_index,
                        content=piece,
                        source_type=segment.source_type,
                        scene_ref=segment.scene_ref,
                    )
                )
                next_index += 1

        return drafts
