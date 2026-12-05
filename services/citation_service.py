"""The :class:`CitationService`.

Responsibility: retrieve **verified** citation relationships for a set of
:class:`Paper` objects.

Two operations are provided:

* :meth:`get_internal_citations` — direct citation edges between the original
  search-result papers.
* :meth:`get_external_citations` — additional papers that cite or are cited by
  the original papers, fetched from OpenAlex.

Every relationship is backed by actual OpenAlex data: outgoing references come
from each work's ``referenced_works`` field, and incoming citations come from
the ``cites`` filter. No relationship is inferred from title, author, or topic
similarity.
"""

from __future__ import annotations

from typing import Any

from api.openalex_client import OpenAlexClient
from database.database_manager import DatabaseManager
from models.paper import Paper
from repositories.citation_repository import CitationRepository
from repositories.paper_repository import PaperRepository


class CitationService:
    """Retrieves verified citation relationships for a set of papers."""

    # --- Caps that bound API volume and graph size ---------------------- #
    MAX_PAPERS_TO_QUERY_FOR_CITERS = 15  # original papers queried for incoming.
    MAX_OUTGOING_REF_IDS = 40  # distinct referenced IDs fetched per call.
    MAX_INCOMING_PAPERS = 30  # external citing papers kept.
    MAX_EXTERNAL_PAPERS = 50  # overall cap on returned external papers.

    def __init__(
        self,
        client: OpenAlexClient,
        paper_repository: PaperRepository,
        citation_repository: CitationRepository,
        database: DatabaseManager | None = None,
    ) -> None:
        self.client = client
        self.paper_repository = paper_repository
        self.citation_repository = citation_repository
        self.database = database

    # ------------------------------------------------------------------ #
    # Internal citations
    # ------------------------------------------------------------------ #
    def get_internal_citations(
        self, papers: list[Paper]
    ) -> list[tuple[str, str]]:
        """Return verified ``(citing_id, cited_id)`` edges among ``papers``.

        Only edges whose target is one of the provided papers are returned —
        this is the induced citation subgraph of the search results.
        """
        return self.citation_repository.get_citations_between(papers)

    # ------------------------------------------------------------------ #
    # External citations
    # ------------------------------------------------------------------ #
    def get_external_citations(
        self, papers: list[Paper], limit_per_paper: int = 20
    ) -> list[Paper]:
        """Return external papers connected to ``papers`` by real citations.

        External papers come from two verified sources:

        1. **Outgoing references** — papers cited by the originals (taken from
           each original's ``referenced_works``).
        2. **Incoming citations** — papers that cite the originals (retrieved
           via the OpenAlex ``cites`` filter).

        The total number of external papers is capped to prevent excessive
        graph expansion and API usage.
        """
        if not papers:
            return []

        original_ids = {p.work_id for p in papers if p and p.work_id}
        external_raw: list[dict[str, Any]] = []

        # 1. Outgoing references: collect referenced IDs not among originals.
        ref_ids: list[str] = []
        seen_refs: set[str] = set()
        for paper in papers:
            for ref_id in self.citation_repository.get_references(paper):
                if ref_id in original_ids or ref_id in seen_refs:
                    continue
                seen_refs.add(ref_id)
                ref_ids.append(ref_id)
                if len(ref_ids) >= self.MAX_OUTGOING_REF_IDS:
                    break
            if len(ref_ids) >= self.MAX_OUTGOING_REF_IDS:
                break

        if ref_ids:
            try:
                outgoing = self.client.get_works_by_ids(ref_ids)
            except Exception:
                outgoing = []
            external_raw.extend(outgoing)

        # 2. Incoming citations: query a bounded subset of original papers.
        queried = papers[: self.MAX_PAPERS_TO_QUERY_FOR_CITERS]
        incoming_count = 0
        for paper in queried:
            if incoming_count >= self.MAX_INCOMING_PAPERS:
                break
            try:
                citers = self.client.get_citing_works(
                    paper.work_id,
                    limit=min(limit_per_paper, self.MAX_INCOMING_PAPERS),
                )
            except Exception:
                citers = []
            for raw in citers:
                external_raw.append(raw)
                incoming_count += 1
                if incoming_count >= self.MAX_INCOMING_PAPERS:
                    break

        # Convert + de-duplicate, excluding originals.
        external_papers = self.paper_repository.parse_papers(external_raw)
        external_papers = [
            p for p in external_papers if p.work_id not in original_ids
        ]
        external_papers = external_papers[: self.MAX_EXTERNAL_PAPERS]

        # Persist to the local cache when available (best-effort).
        if self.database is not None:
            try:
                self.database.save_papers(external_papers)
            except Exception:
                pass

        return external_papers
