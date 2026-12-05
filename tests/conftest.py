"""Shared fixtures and helpers for the test suite.

No test in this suite makes a live OpenAlex request. All API behaviour is
simulated through :class:`MockOpenAlexClient` and canned raw payloads produced
by :func:`make_work`.
"""

from __future__ import annotations

from typing import Any

import pytest

from api.openalex_client import OpenAlexAPIError


def make_work(
    work_id: str,
    title: str = "Untitled paper",
    authors: list[str] | None = None,
    year: int | None = 2020,
    cited_by: int = 0,
    refs: list[str] | None = None,
    doi: str | None = None,
    ref_count: int | None = None,
) -> dict[str, Any]:
    """Build a minimal but realistic OpenAlex work payload."""
    referenced = refs or []
    return {
        "id": f"https://openalex.org/{work_id}",
        "title": title,
        "authorships": [
            {"author": {"display_name": name}} for name in (authors or [])
        ],
        "publication_year": year,
        "publication_date": f"{year}-01-01" if year else None,
        "cited_by_count": cited_by,
        "referenced_works_count": (
            ref_count if ref_count is not None else len(referenced)
        ),
        "doi": doi,
        "referenced_works": [
            f"https://openalex.org/{r}" for r in referenced
        ],
    }


class MockOpenAlexClient:
    """In-memory stand-in for :class:`OpenAlexClient` used by the services."""

    def __init__(self, api_key: str = "test-api-key") -> None:
        self.api_key = api_key
        self.search_payloads: dict[str, dict[str, Any]] = {}
        self.works_by_id: dict[str, dict[str, Any]] = {}
        self.citing_by_id: dict[str, list[dict[str, Any]]] = {}
        self.calls: list[tuple[Any, ...]] = []

    # --- OpenAlexClient-compatible surface ----------------------------- #
    def search_works(
        self, query: str, page: int = 1, per_page: int = 100
    ) -> dict[str, Any]:
        self.calls.append(("search", query, page, per_page))
        payload = self.search_payloads.get(
            query, {"meta": {"count": 0}, "results": []}
        )
        results = payload.get("results", [])
        start = (page - 1) * per_page
        page_results = results[start : start + per_page]
        return {
            "meta": {"count": payload.get("meta", {}).get("count", len(results))},
            "results": page_results,
        }

    def get_work(self, work_id: str) -> dict[str, Any]:
        self.calls.append(("get_work", work_id))
        wid = str(work_id).rsplit("/", 1)[-1]
        if wid in self.works_by_id:
            return self.works_by_id[wid]
        raise OpenAlexAPIError(f"Work {work_id} not found.")

    def get_works_by_ids(self, work_ids: list[str]) -> list[dict[str, Any]]:
        self.calls.append(("get_works_by_ids", tuple(work_ids)))
        out: list[dict[str, Any]] = []
        for wid in work_ids:
            bare = str(wid).rsplit("/", 1)[-1]
            if bare in self.works_by_id:
                out.append(self.works_by_id[bare])
        return out

    def get_citing_works(
        self, work_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        self.calls.append(("get_citing_works", work_id, limit))
        wid = str(work_id).rsplit("/", 1)[-1]
        return list(self.citing_by_id.get(wid, []))[:limit]


# ---------------------------------------------------------------------- #
# Fixtures
# ---------------------------------------------------------------------- #
@pytest.fixture
def mock_client() -> MockOpenAlexClient:
    return MockOpenAlexClient()


@pytest.fixture
def make_raw_work():
    """Expose the :func:`make_work` builder to tests."""
    return make_work


@pytest.fixture
def paper_repository(mock_client):
    from repositories.paper_repository import PaperRepository

    return PaperRepository(client=mock_client)


@pytest.fixture
def citation_repository():
    from repositories.citation_repository import CitationRepository

    return CitationRepository()
