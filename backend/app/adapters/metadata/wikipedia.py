"""Wikipedia MediaWiki API adapter fetching ordered Plot/Synopsis paragraphs."""

import re

import httpx

from app.domain.models import MediaType

WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
_SECTION_HEADING_RE = re.compile(r"^(==+)\s*([^=]+?)\s*\1\s*$", re.MULTILINE)
_PLOT_HEADING_PRIORITY = ("plot", "plot summary", "premise", "synopsis")
_USER_AGENT = "SpoiledApp/1.0 (https://spoiled-lake.vercel.app; spoiler-safe story companion)"


def extract_plot_paragraphs(wikitext_extract: str) -> list[str]:
    """Extract clean ordered paragraphs strictly from the Plot/Premise/Synopsis section."""
    if not wikitext_extract.strip():
        return []

    matches = list(_SECTION_HEADING_RE.finditer(wikitext_extract))
    if not matches:
        return [p.strip() for p in wikitext_extract.split("\n\n") if len(p.strip()) >= 40]

    for target in _PLOT_HEADING_PRIORITY:
        for idx, match in enumerate(matches):
            level = len(match.group(1))
            heading = match.group(2).strip().lower()
            if heading != target:
                continue
            start = match.end()
            end = len(wikitext_extract)
            for next_match in matches[idx + 1 :]:
                if len(next_match.group(1)) <= level:
                    end = next_match.start()
                    break
            section = wikitext_extract[start:end]
            paragraphs = []
            for block in section.split("\n"):
                cleaned = block.strip()
                if not cleaned or cleaned.startswith("==="):
                    continue
                if len(cleaned) >= 35:
                    paragraphs.append(cleaned)
            if paragraphs:
                return paragraphs

    return []


class WikipediaPlotAdapter:
    """Async MediaWiki client fetching spoiler-ordered plot paragraphs for movies & shows."""

    def __init__(self, timeout_seconds: float = 10.0) -> None:
        self._timeout = timeout_seconds

    async def fetch_plot_paragraphs(
        self,
        title_name: str,
        media_type: MediaType,
        year_hint: str | None = None,
    ) -> tuple[str | None, list[str]]:
        """Return (article_title, ordered_plot_paragraphs) from English Wikipedia."""
        if not title_name.strip():
            return None, []

        suffix = "film" if media_type == MediaType.MOVIE else (
            "novel" if media_type == MediaType.BOOK else "TV series"
        )
        queries = [
            f"{title_name} {year_hint} {suffix}".strip() if year_hint else f"{title_name} {suffix}",
            title_name,
        ]
        headers = {"User-Agent": _USER_AGENT}

        async with httpx.AsyncClient(timeout=self._timeout, headers=headers) as client:
            for query in queries:
                search_resp = await client.get(
                    WIKIPEDIA_API_URL,
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "srlimit": 3,
                        "format": "json",
                    },
                )
                search_resp.raise_for_status()
                results = (search_resp.json().get("query") or {}).get("search") or []
                for hit in results:
                    page_title = str(hit.get("title") or "").strip()
                    if not page_title:
                        continue
                    page_resp = await client.get(
                        WIKIPEDIA_API_URL,
                        params={
                            "action": "query",
                            "prop": "extracts",
                            "explaintext": 1,
                            "titles": page_title,
                            "format": "json",
                        },
                    )
                    page_resp.raise_for_status()
                    pages = (page_resp.json().get("query") or {}).get("pages") or {}
                    for page in pages.values():
                        extract = str(page.get("extract") or "")
                        paragraphs = extract_plot_paragraphs(extract)
                        if paragraphs:
                            return page_title, paragraphs

        return None, []
