"""Markdown parser preserving heading hierarchy as scene references."""

import re

from app.domain.models import ParsedSegment

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


class MarkdownSectionParser:
    """Parses markdown recaps or chapters into heading-scoped ParsedSegments."""

    def __init__(self, source_type: str = "markdown") -> None:
        self.source_type = source_type

    def parse(self, raw_content: str) -> list[ParsedSegment]:
        """Split markdown by headings while keeping heading breadcrumbs as scene_ref."""
        normalized = raw_content.lstrip("\ufeff").replace("\r\n", "\n").strip()
        if not normalized:
            return []

        heading_stack: list[tuple[int, str]] = []
        body_lines: list[str] = []
        segments: list[ParsedSegment] = []

        def _flush() -> None:
            text = "\n".join(body_lines).strip()
            body_lines.clear()
            if not text:
                return
            scene_ref = " > ".join(title for _, title in heading_stack) if heading_stack else None
            segments.append(
                ParsedSegment(
                    text=text,
                    source_type=self.source_type,
                    scene_ref=scene_ref,
                )
            )

        for line in normalized.splitlines():
            heading_match = _HEADING_RE.match(line)
            if heading_match:
                _flush()
                level = len(heading_match.group(1))
                title = heading_match.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
            else:
                body_lines.append(line)

        _flush()
        return segments
