"""SRT subtitle parser grouping timestamped dialogue cues into scene segments."""

import re

from app.domain.models import ParsedSegment

_TIMESTAMP_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,\.]\d{3})"
)
_TAG_RE = re.compile(r"<[^>]+>|\{\\[^}]+\}")


def _to_seconds(ts: str) -> float:
    hms, ms = ts.replace(",", ".").split(".")
    hours, minutes, seconds = (int(part) for part in hms.split(":"))
    return hours * 3600 + minutes * 60 + seconds + int(ms) / 1000.0


def _short_ts(ts: str) -> str:
    return ts.replace(",", ".").split(".", maxsplit=1)[0]


def _clean_dialogue_lines(lines: list[str]) -> str:
    cleaned: list[str] = []
    for raw in lines:
        text = _TAG_RE.sub("", raw).strip()
        if text:
            cleaned.append(text)
    return " ".join(cleaned)


class SrtSubtitleParser:
    """Parses .srt subtitle text into timestamped ParsedSegment dialogue windows."""

    source_type: str = "srt"

    def __init__(
        self,
        scene_gap_seconds: float = 15.0,
        max_cues_per_segment: int = 10,
        max_segment_chars: int = 700,
    ) -> None:
        self._scene_gap_seconds = scene_gap_seconds
        self._max_cues_per_segment = max_cues_per_segment
        self._max_segment_chars = max_segment_chars

    def parse(self, raw_content: str) -> list[ParsedSegment]:
        """Parse raw SRT content into timestamp-range segments."""
        normalized = raw_content.lstrip("\ufeff").replace("\r\n", "\n").strip()
        if not normalized:
            return []

        blocks = re.split(r"\n\s*\n", normalized)
        cues: list[tuple[str, str, float, float, str]] = []

        for block in blocks:
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if not lines:
                continue

            ts_idx = 0 if _TIMESTAMP_RE.search(lines[0]) else 1
            if ts_idx >= len(lines):
                continue

            match = _TIMESTAMP_RE.search(lines[ts_idx])
            if not match:
                continue

            dialogue = _clean_dialogue_lines(lines[ts_idx + 1 :])
            if not dialogue:
                continue

            start_ts = match.group("start")
            end_ts = match.group("end")
            cues.append(
                (start_ts, end_ts, _to_seconds(start_ts), _to_seconds(end_ts), dialogue)
            )

        if not cues:
            return []

        segments: list[ParsedSegment] = []
        buf_lines: list[str] = []
        buf_chars = 0
        seg_start = cues[0][0]
        seg_end = cues[0][1]
        prev_end_sec = cues[0][3]

        for start_ts, end_ts, start_sec, end_sec, dialogue in cues:
            gap = start_sec - prev_end_sec
            would_exceed_cues = len(buf_lines) >= self._max_cues_per_segment
            would_exceed_chars = buf_chars + len(dialogue) + 1 > self._max_segment_chars

            if buf_lines and (
                gap > self._scene_gap_seconds or would_exceed_cues or would_exceed_chars
            ):
                segments.append(
                    ParsedSegment(
                        text=" ".join(buf_lines),
                        source_type=self.source_type,
                        scene_ref=f"{_short_ts(seg_start)}-{_short_ts(seg_end)}",
                    )
                )
                buf_lines = []
                buf_chars = 0
                seg_start = start_ts

            buf_lines.append(dialogue)
            buf_chars += len(dialogue) + 1
            seg_end = end_ts
            prev_end_sec = end_sec

        if buf_lines:
            segments.append(
                ParsedSegment(
                    text=" ".join(buf_lines),
                    source_type=self.source_type,
                    scene_ref=f"{_short_ts(seg_start)}-{_short_ts(seg_end)}",
                )
            )

        return segments
