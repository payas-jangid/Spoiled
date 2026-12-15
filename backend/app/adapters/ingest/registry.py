"""Registry of built-in IngestionSourceAdapter implementations."""

from app.adapters.ingest.markdown import MarkdownSectionParser
from app.adapters.ingest.srt import SrtSubtitleParser
from app.domain.ports import IngestionSourceAdapter


def default_source_adapters() -> dict[str, IngestionSourceAdapter]:
    """Return all built-in ingestion parsers keyed by source_type."""
    return {
        "srt": SrtSubtitleParser(),
        "markdown": MarkdownSectionParser(source_type="markdown"),
        "recap": MarkdownSectionParser(source_type="recap"),
        "chapter": MarkdownSectionParser(source_type="chapter"),
    }
