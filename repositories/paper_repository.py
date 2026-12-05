"""The :class:`PaperRepository`.

Responsibility: convert raw OpenAlex work payloads into :class:`Paper` domain
objects, and (optionally) fetch a single work through the injected
:class:`OpenAlexClient`.

This class contains **no** graph logic and performs **no** citation inference.
It only maps fields and tolerates missing / incomplete metadata.
"""

from __future__ import annotations

from typing import Any

from api.openalex_client import OpenAlexClient
from models.paper import Paper


def _extract_work_id(value: Any) -> str:
    """Return the bare OpenAlex ID (``W123``) from a URL or bare string."""
    if not value:
        return ""
    text = str(value).strip()
    if text.startswith("http"):
        return text.rsplit("/", 1)[-1]
    return text


def _extract_doi(value: Any) -> str | None:
    """Return a normalised DOI string (URL form preserved) or ``None``."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text


class PaperRepository:
    """Parses OpenAlex work payloads into :class:`Paper` objects."""

    def __init__(self, client: OpenAlexClient) -> None:
        self.client = client

    # ------------------------------------------------------------------ #
    # Parsing
    # ------------------------------------------------------------------ #
    def parse_paper(self, raw_data: dict[str, Any]) -> Paper:
        """Build a :class:`Paper` from a single OpenAlex work payload.

        Missing fields are represented as missing (empty / ``None`` / ``0``),
        never fabricated.
        """
        if not isinstance(raw_data, dict):
            raise ValueError("raw_data must be a dict.")

        work_id = _extract_work_id(raw_data.get("id"))
        if not work_id:
            raise ValueError("OpenAlex work payload is missing an id.")

        title = raw_data.get("title")
        title = str(title).strip() if title else ""

        authors = self._extract_authors(raw_data)

        publication_year = raw_data.get("publication_year")
        if publication_year is None:
            publication_year = self._extract_year_from_date(raw_data)
        try:
            publication_year = int(publication_year) if publication_year else None
        except (TypeError, ValueError):
            publication_year = None

        # Incoming citations.
        citation_count = int(raw_data.get("cited_by_count") or 0)
        # Outgoing references count.
        references_count = int(
            raw_data.get("referenced_works_count")
            or len(raw_data.get("referenced_works") or [])
            or 0
        )

        doi = _extract_doi(raw_data.get("doi"))

        referenced_works = [
            _extract_work_id(wid)
            for wid in (raw_data.get("referenced_works") or [])
            if wid
        ]
        referenced_works = [wid for wid in referenced_works if wid]

        return Paper(
            work_id=work_id,
            title=title,
            authors=authors,
            publication_year=publication_year,
            citation_count=citation_count,
            references_count=references_count,
            doi=doi,
            referenced_works=referenced_works,
        )

    def parse_papers(self, raw_data: list[dict[str, Any]]) -> list[Paper]:
        """Build a list of :class:`Paper` objects, removing duplicates by ID."""
        if not raw_data:
            return []

        papers: list[Paper] = []
        seen: set[str] = set()
        for raw in raw_data:
            if not isinstance(raw, dict):
                continue
            paper = self.parse_paper(raw)
            if paper.work_id in seen:
                continue
            seen.add(paper.work_id)
            papers.append(paper)
        return papers

    # ------------------------------------------------------------------ #
    # Single-work retrieval
    # ------------------------------------------------------------------ #
    def get_paper(self, work_id: str) -> Paper | None:
        """Fetch and parse a single work by ID; ``None`` if not found."""
        if not work_id:
            return None
        try:
            raw = self.client.get_work(work_id)
        except Exception:
            return None
        if not isinstance(raw, dict) or not raw.get("id"):
            return None
        return self.parse_paper(raw)

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _extract_authors(raw_data: dict[str, Any]) -> list[str]:
        """Return a list of author display names from ``authorships``."""
        authorships = raw_data.get("authorships") or []
        if not isinstance(authorships, list):
            return []
        names: list[str] = []
        for entry in authorships:
            if not isinstance(entry, dict):
                continue
            author = entry.get("author")
            name = None
            if isinstance(author, dict):
                name = author.get("display_name")
            if not name:
                name = entry.get("raw_author_name")
            if name:
                names.append(str(name).strip())
        return names

    @staticmethod
    def _extract_year_from_date(raw_data: dict[str, Any]) -> int | None:
        """Derive a publication year from ``publication_date`` (YYYY-MM-DD)."""
        date_value = raw_data.get("publication_date")
        if not date_value:
            return None
        try:
            return int(str(date_value).strip()[:4])
        except (TypeError, ValueError):
            return None
