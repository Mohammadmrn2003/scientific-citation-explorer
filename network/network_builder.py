"""The :class:`NetworkBuilder`.

Responsibility: construct NetworkX directed graphs that represent verified
citation relationships.

Citation direction
------------------
If **Paper A cites Paper B**, the graph contains ``add_edge(A.work_id,
B.work_id)``. The arrow always points from the *citing* paper to the *cited*
paper. Edges are produced **only** from each paper's ``referenced_works``
membership — never from title, author, or topic similarity.

Two builders are provided:

* :meth:`build_internal_network` — the induced subgraph of the original search
  results (Mode A: Direct Citation Network).
* :meth:`build_extended_network` — originals plus verified external papers
  (Mode B: Extended Citation Network).
"""

from __future__ import annotations

from typing import Any

import networkx as nx

from models.paper import Paper
from repositories.citation_repository import CitationRepository


class NetworkBuilder:
    """Builds directed citation graphs from :class:`Paper` objects."""

    # Node attribute keys (kept in one place so the visualizer stays in sync).
    ATTR_TITLE = "title"
    ATTR_AUTHORS = "authors"
    ATTR_YEAR = "year"
    ATTR_CITATION_COUNT = "citation_count"
    ATTR_REFERENCES_COUNT = "references_count"
    ATTR_DOI = "doi"
    ATTR_IS_MAIN = "is_main"
    ATTR_LABEL = "label"

    def __init__(self, citation_repository: CitationRepository) -> None:
        self.citation_repository = citation_repository

    # ------------------------------------------------------------------ #
    # Public builders
    # ------------------------------------------------------------------ #
    def build_internal_network(self, papers: list[Paper]) -> nx.DiGraph:
        """Build Mode A: the induced citation subgraph of the search results.

        Every original paper becomes a node; edges exist only where one
        original cites another original (verified via ``referenced_works``).
        """
        graph = nx.DiGraph()
        self._add_paper_nodes(graph, papers, is_main=True)
        self._add_verified_edges(graph, papers)
        return graph

    def build_extended_network(
        self,
        papers: list[Paper],
        external_papers: list[Paper],
    ) -> nx.DiGraph:
        """Build Mode B: originals plus verified external papers.

        External papers are included only when connected through a real
        citation edge to a node in the graph. Edges are recomputed over the
        combined set so every arrow reflects a verified ``referenced_works``
        relationship.
        """
        graph = nx.DiGraph()
        self._add_paper_nodes(graph, papers, is_main=True)
        self._add_paper_nodes(graph, external_papers, is_main=False)

        combined = list(papers) + list(external_papers)
        self._add_verified_edges(graph, combined)
        return graph

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    def _add_paper_nodes(
        self,
        graph: nx.DiGraph,
        papers: list[Paper],
        is_main: bool,
    ) -> None:
        """Add each paper as a node carrying its metadata as attributes."""
        for paper in papers:
            if not paper or not paper.work_id:
                continue
            if graph.has_node(paper.work_id):
                # If a paper appears in both sets, keep the "main" flag.
                if is_main:
                    graph.nodes[paper.work_id][self.ATTR_IS_MAIN] = True
                continue
            attrs: dict[str, Any] = {
                self.ATTR_TITLE: paper.title or "",
                self.ATTR_AUTHORS: list(paper.authors),
                self.ATTR_YEAR: paper.publication_year,
                self.ATTR_CITATION_COUNT: int(paper.citation_count or 0),
                self.ATTR_REFERENCES_COUNT: int(paper.references_count or 0),
                self.ATTR_DOI: paper.doi,
                self.ATTR_IS_MAIN: bool(is_main),
                self.ATTR_LABEL: paper.short_label,
            }
            graph.add_node(paper.work_id, **attrs)

    def _add_verified_edges(
        self,
        graph: nx.DiGraph,
        papers: list[Paper],
    ) -> None:
        """Add citation edges verified by ``referenced_works`` membership.

        Only edges whose both endpoints are already nodes in ``graph`` are
        added, guaranteeing no dangling references and no fabricated links.
        """
        edges = self.citation_repository.get_citations_between(papers)
        for citing_id, cited_id in edges:
            # Both endpoints must be present in the graph.
            if graph.has_node(citing_id) and graph.has_node(cited_id):
                # DiGraph.add_edge is idempotent for the same (u, v).
                graph.add_edge(citing_id, cited_id)
