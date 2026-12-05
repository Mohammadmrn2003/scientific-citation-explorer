"""Tests for citation network construction (internal & extended), graph
filtering, node limits, and preservation of original papers.
"""

from __future__ import annotations

import networkx as nx
import pytest

from models.paper import Paper
from network.network_builder import NetworkBuilder
from network.network_filter import NetworkFilter
from repositories.citation_repository import CitationRepository


@pytest.fixture
def network_builder():
    return NetworkBuilder(citation_repository=CitationRepository())


@pytest.fixture
def network_filter():
    return NetworkFilter()


# ---------------------------------------------------------------------- #
# Internal network (Mode A)
# ---------------------------------------------------------------------- #
def test_internal_network_nodes_and_edges(network_builder):
    a = Paper(work_id="A", referenced_works=["B", "C"])
    b = Paper(work_id="B", referenced_works=["C"])
    c = Paper(work_id="C")
    graph = network_builder.build_internal_network([a, b, c])

    assert set(graph.nodes()) == {"A", "B", "C"}
    assert set(graph.edges()) == {("A", "B"), ("A", "C"), ("B", "C")}


def test_internal_network_direction(network_builder):
    """A cites B => edge A -> B."""
    a = Paper(work_id="A", referenced_works=["B"])
    b = Paper(work_id="B")
    graph = network_builder.build_internal_network([a, b])
    assert graph.has_edge("A", "B")
    assert not graph.has_edge("B", "A")


def test_internal_network_excludes_external_references(network_builder):
    """A reference to a paper not in the set produces neither node nor edge."""
    a = Paper(work_id="A", referenced_works=["B", "X"])  # X not provided
    b = Paper(work_id="B")
    graph = network_builder.build_internal_network([a, b])

    assert "X" not in graph.nodes()
    assert not graph.has_edge("A", "X")
    assert set(graph.edges()) == {("A", "B")}


def test_internal_network_no_fabricated_edges(network_builder):
    """No references => no edges, even with identical titles/authors."""
    a = Paper(work_id="A", title="same", authors=["x"])
    b = Paper(work_id="B", title="same", authors=["x"])
    graph = network_builder.build_internal_network([a, b])
    assert graph.number_of_edges() == 0
    assert set(graph.nodes()) == {"A", "B"}


def test_internal_network_node_attributes(network_builder):
    a = Paper(
        work_id="A",
        title="Title",
        authors=["Auth"],
        publication_year=2020,
        citation_count=42,
        references_count=1,
        doi="https://doi.org/x",
        referenced_works=["B"],
    )
    b = Paper(work_id="B")
    graph = network_builder.build_internal_network([a, b])
    attrs = graph.nodes["A"]
    assert attrs["title"] == "Title"
    assert attrs["citation_count"] == 42
    assert attrs["is_main"] is True
    assert attrs["doi"] == "https://doi.org/x"


# ---------------------------------------------------------------------- #
# Extended network (Mode B)
# ---------------------------------------------------------------------- #
def test_extended_network_includes_outgoing_reference(network_builder):
    """A cites external X => node X added, edge A -> X."""
    a = Paper(work_id="A", referenced_works=["X"])
    x = Paper(work_id="X")
    graph = network_builder.build_extended_network([a], [x])

    assert "X" in graph.nodes()
    assert graph.has_edge("A", "X")
    assert graph.nodes["A"]["is_main"] is True
    assert graph.nodes["X"]["is_main"] is False


def test_extended_network_includes_incoming_citer(network_builder):
    """External WC cites A => edge WC -> A."""
    a = Paper(work_id="A")
    wc = Paper(work_id="WC", referenced_works=["A"])
    graph = network_builder.build_extended_network([a], [wc])

    assert "WC" in graph.nodes()
    assert graph.has_edge("WC", "A")
    assert not graph.has_edge("A", "WC")


def test_extended_network_no_multihop_fabrication(network_builder):
    """A -> X -> B does NOT imply a direct A -> B edge."""
    a = Paper(work_id="A", referenced_works=["X"])
    b = Paper(work_id="B")
    x = Paper(work_id="X", referenced_works=["B"])  # A -> X -> B
    graph = network_builder.build_extended_network([a, b], [x])

    assert graph.has_edge("A", "X")
    assert graph.has_edge("X", "B")
    assert not graph.has_edge("A", "B")  # no fabricated direct edge


def test_extended_network_preserves_all_originals(network_builder):
    """All original papers remain nodes even if isolated."""
    a = Paper(work_id="A")
    b = Paper(work_id="B")
    graph = network_builder.build_extended_network([a, b], [])
    assert {"A", "B"} <= set(graph.nodes())


# ---------------------------------------------------------------------- #
# NetworkFilter
# ---------------------------------------------------------------------- #
def _make_extended_graph(network_builder, n_main=3, n_external=5):
    """Build a small graph with main + external nodes for filter tests."""
    mains = [Paper(work_id=f"M{i}", referenced_works=["E0"]) for i in range(n_main)]
    externals = [
        Paper(
            work_id=f"E{i}",
            citation_count=10 - i,  # decreasing relevance
        )
        for i in range(n_external)
    ]
    return network_builder.build_extended_network(mains, externals), mains, externals


def test_limit_nodes_preserves_main(network_builder, network_filter):
    graph, mains, externals = _make_extended_graph(network_builder, 3, 5)
    # 3 main + 5 external = 8 nodes; cap at 6 -> 2 external removed.
    filtered = network_filter.limit_nodes(graph, max_nodes=6)
    main_ids = {m.work_id for m in mains}
    assert main_ids <= set(filtered.nodes())
    assert filtered.number_of_nodes() == 6


def test_limit_nodes_never_removes_main(network_builder, network_filter):
    """max_nodes below the main count still keeps every main paper."""
    graph, mains, _ = _make_extended_graph(network_builder, 5, 3)
    filtered = network_filter.limit_nodes(graph, max_nodes=2)
    main_ids = {m.work_id for m in mains}
    assert main_ids <= set(filtered.nodes())
    # All externals removed; all mains kept.
    assert filtered.number_of_nodes() == 5


def test_limit_nodes_no_new_edges(network_builder, network_filter):
    graph, _, _ = _make_extended_graph(network_builder, 3, 5)
    filtered = network_filter.limit_nodes(graph, max_nodes=4)
    assert set(filtered.edges()).issubset(set(graph.edges()))


def test_limit_nodes_removes_least_relevant_first(network_builder, network_filter):
    """Externals with the lowest citation count are removed first."""
    graph, _, _ = _make_extended_graph(network_builder, 2, 4)
    # Externals E0..E3 have citation_count 10,9,8,7. Keeping 3 -> E3 dropped.
    filtered = network_filter.limit_nodes(graph, max_nodes=5)
    assert "E0" in filtered.nodes()  # highest citations kept
    assert "E3" not in filtered.nodes()  # lowest dropped


def test_remove_isolated_preserves_main(network_builder, network_filter):
    graph = nx.DiGraph()
    graph.add_node("MAIN", **{
        "title": "t", "authors": [], "year": None, "citation_count": 0,
        "references_count": 0, "doi": None, "is_main": True, "label": "MAIN",
    })
    graph.add_node("EXT", **{
        "title": "t", "authors": [], "year": None, "citation_count": 0,
        "references_count": 0, "doi": None, "is_main": False, "label": "EXT",
    })
    filtered = network_filter.remove_isolated_nodes(graph)
    assert "MAIN" in filtered.nodes()
    assert "EXT" not in filtered.nodes()


def test_remove_duplicate_edges_strips_self_loops(network_builder, network_filter):
    graph = nx.DiGraph()
    graph.add_node("A", **{
        "title": "t", "authors": [], "year": None, "citation_count": 0,
        "references_count": 0, "doi": None, "is_main": True, "label": "A",
    })
    graph.add_edge("A", "A")  # self-loop
    graph.add_edge("A", "A")
    filtered = network_filter.remove_duplicate_edges(graph)
    assert not filtered.has_edge("A", "A")
    assert filtered.number_of_edges() == 0


def test_remove_duplicate_edges_idempotent(network_builder, network_filter):
    a = Paper(work_id="A", referenced_works=["B", "B"])
    b = Paper(work_id="B")
    graph = network_builder.build_internal_network([a, b])
    filtered = network_filter.remove_duplicate_edges(graph)
    assert list(filtered.edges()) == [("A", "B")]


def test_filter_chain_preserves_citation_accuracy(network_builder, network_filter):
    """After filtering, surviving edges are a verified subset."""
    a = Paper(work_id="A", referenced_works=["B", "E"])
    b = Paper(work_id="B")
    e = Paper(work_id="E", citation_count=1)
    graph = network_builder.build_extended_network([a, b], [e])

    filtered = network_filter.limit_nodes(graph, max_nodes=2)
    filtered = network_filter.remove_duplicate_edges(filtered)
    filtered = network_filter.remove_isolated_nodes(filtered)

    # Every surviving edge must be one of the original verified edges.
    assert set(filtered.edges()).issubset({("A", "B"), ("A", "E")})
    # Main papers A, B are preserved regardless.
    assert {"A", "B"} <= set(filtered.nodes())
