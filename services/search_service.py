"""The :class:`SearchService`.

Responsibility: orchestrate a paper search — call the OpenAlex client, paginate
the results, convert raw payloads into :class:`Paper` objects via the
:class:`PaperRepository`, remove duplicates, and return a
:class:`SearchResult`.

The service holds no parsing logic of its own and no UI logic; it only
coordinates its injected dependencies.
"""

from __future__ import annotations

from typing import Any

from api.openalex_client import OpenAlexClient
from database.database_manager import DatabaseManager
from models.paper import Paper
from models.search_result import SearchResult
from repositories.paper_repository import PaperRepository


class SearchService:
    """Coordinates the search for scientific papers on a research topic."""

    MAX_PAGES = 10  # Safety cap to avoid unbounded pagination.

    def __init__(
        self,
        client: OpenAlexClient,
        repository: PaperRepository,
        database: DatabaseManager | None = None,
    ) -> None:
        self.client = client
        self.repository = repository
        self.database = database

    def search(self, query: str, limit: int = 100) -> SearchResult:
        """Search OpenAlex for ``query`` and return up to ``limit`` papers."""
        if not query or not str(query).strip():
            raise ValueError("Query must be a non-empty string.")

        query = str(query).strip()
        limit = max(1, min(int(limit), 1000))  # hard cap to keep things sane.

        per_page = min(limit, 100)
        raw_papers: list[dict[str, Any]] = []
        total_count = 0

        for page in range(1, self.MAX_PAGES + 1):
            remaining = limit - len(raw_papers)
            if remaining <= 0:
                break

            payload = self.client.search_works(
                query=query, page=page, per_page=min(per_page, remaining)
            )
            total_count = self._extract_total_count(payload, total_count)
            results = self._extract_results(payload)

            if not results:
                break

            raw_papers.extend(results)

            if len(results) < min(per_page, remaining):
                break  # last page reached.

        # Convert + de-duplicate (parse_papers removes duplicate work IDs).
        papers: list[Paper] = self.repository.parse_papers(raw_papers)
        papers = papers[:limit]

        # Persist to the local cache when available (best-effort).
        if self.database is not None:
            try:
                self.database.save_papers(papers)
            except Exception:
                # Caching must never break the search.
                pass

        return SearchResult(query=query, papers=papers, total_count=total_count)

    @staticmethod
    def _extract_results(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, dict):
            results = payload.get("results")
            if isinstance(results, list):
                return results
        return []

    @staticmethod
    def _extract_total_count(payload: Any, fallback: int) -> int:
        if isinstance(payload, dict):
            meta = payload.get("meta")
            if isinstance(meta, dict):
                try:
                    return int(meta.get("count") or 0)
                except (TypeError, ValueError):
                    return fallback
        return fallback
