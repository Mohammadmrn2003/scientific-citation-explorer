"""Section C: the Citation Graph.

The :class:`CitationGraphView` renders the interactive citation network with
two switchable modes:

* **Direct Citation Network** — the induced subgraph of the original search
  results (edges only where one result cites another).
* **Extended Citation Network** — the results plus verified external citing /
  cited papers, with external papers shown in a distinct colour.

Both modes reuse the same original search results. External papers and the
generated HTML are cached so that switching modes does not re-query OpenAlex or
recompute the visualization.
"""

from __future__ import annotations

import hashlib

import networkx as nx
import streamlit as st
import streamlit.components.v1 as components

from models.paper import Paper
from network.network_builder import NetworkBuilder
from network.network_filter import NetworkFilter
from services.citation_service import CitationService
from visualization.graph_visualizer import GraphVisualizer

MODE_DIRECT = "Direct Citation Network"
MODE_EXTENDED = "Extended Citation Network"

DIRECT_MAX_NODES = 100
EXTENDED_MAX_NODES = 90


class CitationGraphView:
    """Renders the interactive citation graph with two visualization modes."""

    def __init__(
        self,
        citation_service: CitationService,
        network_builder: NetworkBuilder,
        network_filter: NetworkFilter,
        graph_visualizer: GraphVisualizer,
    ) -> None:
        self.citation_service = citation_service
        self.network_builder = network_builder
        self.network_filter = network_filter
        self.graph_visualizer = graph_visualizer

    def render(self, papers: list[Paper]) -> None:
        """Render the citation graph section."""
        st.header("Citation Graph")

        if not papers:
            st.info("Run a search above to visualize citation relationships.")
            return

        main_paper_ids = {p.work_id for p in papers if p and p.work_id}

        mode = st.radio(
            "Visualization mode",
            options=[MODE_DIRECT, MODE_EXTENDED],
            horizontal=True,
        )

        with st.spinner("Building citation network\u2026"):
            graph = self._build_graph(mode, papers, main_paper_ids)

        edge_count = graph.number_of_edges()
        node_count = graph.number_of_nodes()

        col_a, col_b, col_c = st.columns(3)
        col_a.metric("Papers (nodes)", node_count)
        col_b.metric("Citations (edges)", edge_count)
        external_count = node_count - len(
            {n for n in graph.nodes() if n in main_paper_ids}
        )
        col_c.metric("External papers", max(external_count, 0))

        if edge_count == 0:
            st.warning(
                "No verified citation relationships were found among these "
                "papers for the selected mode."
            )

        self._render_legend()

        html = self.graph_visualizer.create_visualization(
            graph, main_paper_ids
        )
        components.html(html, height=700, scrolling=False)

    # ------------------------------------------------------------------ #
    # Graph construction (cached)
    # ------------------------------------------------------------------ #
    def _build_graph(
        self,
        mode: str,
        papers: list[Paper],
        main_paper_ids: set[str],
    ) -> nx.DiGraph:
        if mode == MODE_DIRECT:
            graph = self.network_builder.build_internal_network(papers)
            max_nodes = DIRECT_MAX_NODES
        else:
            external_papers = self._get_external_papers(papers)
            graph = self.network_builder.build_extended_network(
                papers, external_papers
            )
            max_nodes = EXTENDED_MAX_NODES

        # Filter: cap node count (preserving main papers), drop duplicates,
        # and remove any external nodes that became isolated after limiting.
        graph = self.network_filter.limit_nodes(graph, max_nodes)
        graph = self.network_filter.remove_duplicate_edges(graph)
        if mode == MODE_EXTENDED:
            graph = self.network_filter.remove_isolated_nodes(graph)
        return graph

    def _get_external_papers(self, papers: list[Paper]) -> list[Paper]:
        """Return cached external papers for the current result set."""
        signature = self._papers_signature(papers)
        cached_sig = st.session_state.get("sce_external_papers_sig")
        if cached_sig == signature and "sce_external_papers" in st.session_state:
            return st.session_state["sce_external_papers"]  # type: ignore[return-value]

        with st.spinner("Fetching external citation data from OpenAlex\u2026"):
            external = self.citation_service.get_external_citations(
                papers, limit_per_paper=20
            )
        st.session_state["sce_external_papers_sig"] = signature
        st.session_state["sce_external_papers"] = external
        return external

    @staticmethod
    def _papers_signature(papers: list[Paper]) -> str:
        """Stable hash of the result set, used to key the external cache."""
        ids = sorted(p.work_id for p in papers if p and p.work_id)
        return hashlib.md5("|".join(ids).encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------ #
    # Legend
    # ------------------------------------------------------------------ #
    def _render_legend(self) -> None:
        main_color = self.graph_visualizer.main_color
        external_color = self.graph_visualizer.external_color
        st.markdown(
            f"""
            <div style="display:flex;gap:1.5rem;align-items:center;
                        font-size:0.9rem;color:#262730;margin-bottom:0.4rem;">
              <span><span style="display:inline-block;width:12px;height:12px;
                        border-radius:50%;background:{main_color};
                        margin-right:6px;vertical-align:middle;"></span>
                Original search-result papers</span>
              <span><span style="display:inline-block;width:12px;height:12px;
                        border-radius:50%;background:{external_color};
                        margin-right:6px;vertical-align:middle;"></span>
                External papers</span>
              <span style="color:#555;">Arrows point from the citing paper
                to the cited paper.</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
