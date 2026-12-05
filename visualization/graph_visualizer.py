"""The :class:`GraphVisualizer`.

Responsibility: convert a NetworkX directed citation graph into an interactive
PyVis HTML visualization.

Visual encoding
---------------
* **Node**  — a scientific paper.
* **Edge**  — a citation relationship; the arrow points from the *citing* paper
  to the *cited* paper.
* **Node size** — proportional to the paper's citation count.
* **Node colour** — main (original) papers use one colour, external papers
  another.
* **Hover** — a tooltip with title, authors, publication year, citation count
  and reference count.

Performance
-----------
The number of displayed nodes is capped, a lightweight Barnes-Hut physics
configuration is used, and generated HTML is cached so that switching between
graph modes does not recompute the visualization.
"""

from __future__ import annotations

import json
from typing import Any

import networkx as nx
from pyvis.network import Network

from network.network_builder import NetworkBuilder


class GraphVisualizer:
    """Renders a citation graph as an interactive PyVis HTML document."""

    MAX_DISPLAY_NODES = 120  # safety cap to keep the browser responsive.

    MAIN_COLOR = "#2E86AB"        # original search-result papers.
    EXTERNAL_COLOR = "#E07A5F"    # external papers.
    EDGE_COLOR = "#B0B0B0"
    HIGHLIGHT_COLOR = "#F2CC8F"

    def __init__(
        self,
        main_color: str = MAIN_COLOR,
        external_color: str = EXTERNAL_COLOR,
        max_display_nodes: int = MAX_DISPLAY_NODES,
    ) -> None:
        self.main_color = main_color
        self.external_color = external_color
        self.max_display_nodes = max(1, int(max_display_nodes))
        # HTML cache keyed by a stable graph signature.
        self._html_cache: dict[str, str] = {}

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def create_visualization(
        self,
        graph: nx.DiGraph,
        main_paper_ids: set[str],
    ) -> str:
        """Return the HTML string for an interactive visualization of ``graph``.

        Parameters
        ----------
        graph:
            The directed citation graph to render.
        main_paper_ids:
            The set of node IDs that are original search-result papers. These
            receive the main colour; all others receive the external colour.
        """
        main_paper_ids = set(main_paper_ids or set())
        cache_key = self._signature(graph, main_paper_ids)
        if cache_key in self._html_cache:
            return self._html_cache[cache_key]

        # Cap the node count for browser responsiveness. Main papers are kept
        # first; the rest are kept by relevance (citation count).
        capped = self._cap_nodes(graph, main_paper_ids)

        net = Network(
            height="650px",
            width="100%",
            directed=True,
            notebook=False,
            bgcolor="#FFFFFF",
            font_color="#262730",
            select_menu=False,
            filter_menu=False,
        )
        net.toggle_physics(True)
        net.toggle_stabilization(True)

        self._add_nodes(net, capped, main_paper_ids)
        self._add_edges(net, capped)

        self._apply_physics(net)

        try:
            html = net.generate_html(
                notebook=False, local=False
            )
        except Exception:
            # Fallback: produce a minimal but valid HTML document.
            html = self._fallback_html(capped, main_paper_ids)

        self._html_cache[cache_key] = html
        return html

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    def _cap_nodes(
        self, graph: nx.DiGraph, main_paper_ids: set[str]
    ) -> nx.DiGraph:
        """Return a subgraph with at most ``max_display_nodes`` nodes."""
        if graph.number_of_nodes() <= self.max_display_nodes:
            return graph

        # Keep all main papers first.
        keep: list[str] = [
            n for n in graph.nodes() if n in main_paper_ids
        ]
        # Then external papers, most relevant first.
        externals = sorted(
            (n for n in graph.nodes() if n not in main_paper_ids),
            key=lambda n: (
                graph.nodes[n].get(NetworkBuilder.ATTR_CITATION_COUNT, 0),
                graph.degree(n),
            ),
            reverse=True,
        )
        for n in externals:
            if len(keep) >= self.max_display_nodes:
                break
            keep.append(n)

        return graph.subgraph(keep).copy()

    def _node_size(self, citation_count: int) -> int:
        """Map a citation count to a node radius in pixels (clamped)."""
        count = max(0, int(citation_count or 0))
        # Square-root scaling keeps highly-cited papers readable without
        # drowning out less-cited ones.
        size = 12 + (count ** 0.5) * 1.2
        return int(max(10, min(size, 55)))

    def _tooltip(self, data: dict[str, Any]) -> str:
        """Build an HTML hover tooltip from a node's metadata."""
        title = data.get(NetworkBuilder.ATTR_TITLE) or "(no title)"
        authors = data.get(NetworkBuilder.ATTR_AUTHORS) or []
        authors_text = ", ".join(authors[:8]) if authors else "(authors unknown)"
        if len(authors) > 8:
            authors_text += f", … (+{len(authors) - 8} more)"
        year = data.get(NetworkBuilder.ATTR_YEAR)
        year_text = str(year) if year else "(year unknown)"
        citation_count = data.get(NetworkBuilder.ATTR_CITATION_COUNT, 0)
        references_count = data.get(NetworkBuilder.ATTR_REFERENCES_COUNT, 0)
        doi = data.get(NetworkBuilder.ATTR_DOI)

        lines = [
            f"<b>{self._escape(title)}</b>",
            f"Authors: {self._escape(authors_text)}",
            f"Year: {self._escape(year_text)}",
            f"Citation count: {int(citation_count or 0)}",
            f"Reference count: {int(references_count or 0)}",
        ]
        if doi:
            lines.append(
                f'DOI: <a href="{self._escape(doi)}" '
                f'target="_blank">{self._escape(doi)}</a>'
            )
        return "<br>".join(lines)

    @staticmethod
    def _escape(text: Any) -> str:
        """Escape characters that would break the HTML tooltip."""
        if text is None:
            return ""
        return (
            str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    def _add_nodes(
        self,
        net: Network,
        graph: nx.DiGraph,
        main_paper_ids: set[str],
    ) -> None:
        """Add nodes with colour, size, label and tooltip."""
        for node, data in graph.nodes(data=True):
            is_main = node in main_paper_ids
            color = self.main_color if is_main else self.external_color
            label = data.get(NetworkBuilder.ATTR_LABEL) or str(node)
            net.add_node(
                node,
                label=self._truncate(label, 30),
                title=self._tooltip(data),
                size=self._node_size(
                    data.get(NetworkBuilder.ATTR_CITATION_COUNT, 0)
                ),
                color=color,
                shape="dot",
            )

    def _add_edges(self, net: Network, graph: nx.DiGraph) -> None:
        """Add directed edges (citing -> cited)."""
        for source, target in graph.edges():
            net.add_edge(
                source,
                target,
                color=self.EDGE_COLOR,
                arrows="to",
                width=1.0,
            )

    def _apply_physics(self, net: Network) -> None:
        """Configure a lightweight physics engine to avoid browser freezing."""
        options = {
            "nodes": {"borderWidth": 1, "borderWidthSelected": 2},
            "edges": {
                "color": {"color": self.EDGE_COLOR, "highlight": self.HIGHLIGHT_COLOR},
                "smooth": {"enabled": False},
                "arrows": {"to": {"enabled": True, "scaleFactor": 0.6}},
            },
            "physics": {
                "enabled": True,
                "solver": "barnesHut",
                "barnesHut": {
                    "gravitationalConstant": -8000,
                    "springLength": 140,
                    "springConstant": 0.04,
                    "damping": 0.4,
                    "avoidOverlap": 0.2,
                },
                "stabilization": {
                    "enabled": True,
                    "iterations": 120,
                    "updateInterval": 50,
                },
                "timestep": 0.35,
            },
            "interaction": {
                "hover": True,
                "tooltipDelay": 120,
                "navigationButtons": False,
                "keyboard": False,
                "dragNodes": True,
                "dragView": True,
                "zoomView": True,
            },
        }
        try:
            net.set_options(json.dumps(options))
        except Exception:
            # If option serialisation fails, fall back to sensible defaults.
            try:
                net.barnes_hut()
            except Exception:
                pass

    @staticmethod
    def _truncate(text: str, length: int) -> str:
        text = text or ""
        if len(text) <= length:
            return text
        return text[: length - 1].rstrip() + "…"

    def _signature(
        self, graph: nx.DiGraph, main_paper_ids: set[str]
    ) -> str:
        """Build a stable cache key from the graph's structure."""
        nodes = sorted(graph.nodes())
        edges = sorted(graph.edges())
        main = sorted(main_paper_ids)
        sizes = [
            graph.nodes[n].get(NetworkBuilder.ATTR_CITATION_COUNT, 0)
            for n in nodes
        ]
        return (
            f"nodes={nodes}|edges={edges}|main={main}|sizes={sizes}"
            f"|colors={self.main_color},{self.external_color}"
            f"|cap={self.max_display_nodes}"
        )

    def _fallback_html(
        self, graph: nx.DiGraph, main_paper_ids: set[str]
    ) -> str:
        """Minimal HTML when PyVis fails to generate the visualization."""
        node_lines = []
        for node in graph.nodes():
            tag = "main" if node in main_paper_ids else "external"
            node_lines.append(f"<li>[{tag}] {self._escape(node)}</li>")
        edge_lines = [
            f"<li>{self._escape(s)} &#8594; {self._escape(t)}</li>"
            for s, t in graph.edges()
        ]
        return (
            "<html><body style='font-family:sans-serif'>"
            "<h3>Citation Graph (fallback view)</h3>"
            f"<p>Nodes: {graph.number_of_nodes()} • "
            f"Edges: {graph.number_of_edges()}</p>"
            "<h4>Papers</h4><ul>" + "".join(node_lines) + "</ul>"
            "<h4>Citations</h4><ul>" + "".join(edge_lines) + "</ul>"
            "</body></html>"
        )
