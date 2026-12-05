"""Tests for citation extraction, citation direction, and the prevention of
fabricated citation relationships.
"""

from __future__ import annotations

import pytest

from models.paper import Paper
from repositories.citation_repository import CitationRepository
from services.citation_service import CitationService

from tests.conftest import MockOpenAlexClient, make_work


# ---------------------------------------------------------------------- #
# CitationRepository.get_references
# ---------------------------------------------------------------------- #
def test_get_references_returns_outgoing_ids(citation_repository):
    paper = Paper(
        work_id="W1",
        referenced_works=[
            "https://openalex.org/W2",
            "W3",
            "https://openalex.org/W2",  # duplicate
        ],
    )
    assert citation_repository.get_references(paper) == ["W2", "W3"]


def test_get_references_empty_when_none(citation_repository):
    paper = Paper(work_id="W1")
    assert citation_repository.get_references(paper) == []


# ---------------------------------------------------------------------- #
# CitationRepository.get_citations_between — direction & verification
# ---------------------------------------------------------------------- #
def test_citations_between_verified_only(citation_repository):
    """Only edges whose target is in the set are returned."""
    a = Paper(work_id="A", referenced_works=["B", "C", "X"])  # X not in set
    b = Paper(work_id="B", referenced_works=["C"])
    c = Paper(work_id="C")
    edges = citation_repository.get_citations_between([a, b, c])
    assert ("A", "B") in edges
    assert ("A", "C") in edges
    assert ("B", "C") in edges
    # No fabricated edge to X (which is not in the set).
    assert all("X" not in edge for edge in edges)
    assert len(edges) == 3


def test_citation_direction_citing_to_cited(citation_repository):
    """Edge is (citing, cited): A cites B -> ('A', 'B')."""
    a = Paper(work_id="A", referenced_works=["B"])
    b = Paper(work_id="B")
    edges = citation_repository.get_citations_between([a, b])
    assert edges == [("A", "B")]


def test_no_fabricated_relationships_from_similarity(citation_repository):
    """Shared authors / titles must NOT create a citation edge."""
    a = Paper(
        work_id="A",
        title="Attention Is All You Need",
        authors=["Vaswani"],
        referenced_works=[],  # A references nothing
    )
    b = Paper(
        work_id="B",
        title="Attention Is All You Need",  # identical title
        authors=["Vaswani"],  # shared author
        referenced_works=[],  # B references nothing
    )
    edges = citation_repository.get_citations_between([a, b])
    assert edges == []


def test_no_self_citation(citation_repository):
    a = Paper(work_id="A", referenced_works=["A"])
    edges = citation_repository.get_citations_between([a])
    assert edges == []


def test_citations_between_empty(citation_repository):
    assert citation_repository.get_citations_between([]) == []


def test_citations_between_dedupes_repeated_refs(citation_repository):
    a = Paper(work_id="A", referenced_works=["B", "B", "B"])
    b = Paper(work_id="B")
    edges = citation_repository.get_citations_between([a, b])
    assert edges == [("A", "B")]


# ---------------------------------------------------------------------- #
# CitationService.get_internal_citations
# ---------------------------------------------------------------------- #
def test_internal_citations_match_repository(mock_client, paper_repository, citation_repository):
    a = Paper(work_id="A", referenced_works=["B"])
    b = Paper(work_id="B", referenced_works=["C"])
    c = Paper(work_id="C")
    service = CitationService(
        client=mock_client,
        paper_repository=paper_repository,
        citation_repository=citation_repository,
    )
    edges = service.get_internal_citations([a, b, c])
    assert set(edges) == {("A", "B"), ("B", "C")}


# ---------------------------------------------------------------------- #
# CitationService.get_external_citations
# ---------------------------------------------------------------------- #
def test_external_citations_exclude_originals(
    mock_client, paper_repository, citation_repository
):
    a = Paper(work_id="A", referenced_works=["X"])  # A cites external X
    originals = [a]

    # X is an outgoing reference of A.
    mock_client.works_by_id["X"] = make_work("X", title="External ref")
    # WC is an incoming citer of A.
    mock_client.citing_by_id["A"] = [make_work("WC", title="Citer")]

    service = CitationService(
        client=mock_client,
        paper_repository=paper_repository,
        citation_repository=citation_repository,
    )
    external = service.get_external_citations(originals, limit_per_paper=5)

    ids = {p.work_id for p in external}
    assert "A" not in ids  # originals never included
    assert "X" in ids  # outgoing reference fetched
    assert "WC" in ids  # incoming citer fetched


def test_external_citations_empty_when_no_papers(
    mock_client, paper_repository, citation_repository
):
    service = CitationService(
        client=mock_client,
        paper_repository=paper_repository,
        citation_repository=citation_repository,
    )
    assert service.get_external_citations([], limit_per_paper=5) == []


def test_external_citations_capped(
    mock_client, paper_repository, citation_repository
):
    """The number of external papers is bounded."""
    a = Paper(work_id="A", referenced_works=["X1", "X2"])
    originals = [a]
    mock_client.works_by_id = {
        "X1": make_work("X1"),
        "X2": make_work("X2"),
    }
    mock_client.citing_by_id["A"] = [make_work(f"WC{i}") for i in range(40)]

    service = CitationService(
        client=mock_client,
        paper_repository=paper_repository,
        citation_repository=citation_repository,
    )
    external = service.get_external_citations(originals, limit_per_paper=20)
    assert len(external) <= CitationService.MAX_EXTERNAL_PAPERS
