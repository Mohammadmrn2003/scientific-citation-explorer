"""The :class:`NetworkFilter`.

Responsibility: control graph size and remove unnecessary nodes **without**
ever fabricating edges or removing original search-result papers.

Rules honoured by every method:

* Original (``is_main=True``) papers are never removed.
* Less-relevant external papers are removed first, ordered by lowest citation
  count then lowest degree.
* No new edges are ever created when filtering.
* Citation accuracy is preserved: the surviving edges are a subset of the
  original edges.
"""

from __future__ import annotations

import networkx as nx

from network.network_builder import NetworkBuilder


class NetworkFilter:
    """Filters citation graphs while preserving original papers."""

    def limit_nodes(self, graph: nx.DiGraph, max_nodes: int) -> nx.DiGraph:
        """Trim ``graph`` to at most ``max_nodes`` nodes.

        Main papers are always kept. External papers are removed, least
        relevant first, until the node count is within ``max_nodes``. If there
        are more main papers than ``max_nodes``, all main papers are still kept
        (originals are never sacrificed for a node limit) and no external
        papers remain.
        """
        if max_nodes is None or max_nodes <= 0:
            return graph.copy()

        result = graph.copy()
        if result.number_of_nodes() <= max_nodes:
            return result

        external_nodes = [
            node
            for node, data in result.nodes(data=True)
            if not data.get(NetworkBuilder.ATTR_IS_MAIN, False)
        ]

        # Rank external nodes by relevance: higher citation count first, then
        # higher degree. We remove the *least* relevant first.
        external_nodes.sort(
            key=lambda n: (
                result.nodes[n].get(NetworkBuilder.ATTR_CITATION_COUNT, 0),
                result.degree(n),
            )
        )

        while result.number_of_nodes() > max_nodes and external_nodes:
            node_to_remove = external_nodes.pop(0)  # least relevant
            result.remove_node(node_to_remove)

        return result

    def remove_isolated_nodes(self, graph: nx.DiGraph) -> nx.DiGraph:
        """Remove nodes with no incident edges, preserving main papers.

        Only isolated *external* nodes are removed; isolated main papers are
        kept because they are part of the induced subgraph of the search
        results and must never be dropped.
        """
        result = graph.copy()
        isolated = [
            node for node in result.nodes() if result.degree(node) == 0
        ]
        for node in isolated:
            if result.nodes[node].get(NetworkBuilder.ATTR_IS_MAIN, False):
                continue  # never remove an original paper.
            result.remove_node(node)
        return result

    def remove_duplicate_edges(self, graph: nx.DiGraph) -> nx.DiGraph:
        """Return a clean :class:`nx.DiGraph` with unique, self-loop-free edges.

        A plain :class:`nx.DiGraph` cannot hold parallel edges, but this method
        also strips any accidental self-loops and rebuilds the graph from its
        unique edge set, guaranteeing a deterministic, duplicate-free result.
        """
        result = nx.DiGraph()
        # Copy node attributes verbatim.
        for node, data in graph.nodes(data=True):
            result.add_node(node, **data)
        # Add each unique edge once, skipping self-loops.
        for source, target in graph.edges():
            if source == target:
                continue
            if not result.has_edge(source, target):
                result.add_edge(source, target)
        return result
