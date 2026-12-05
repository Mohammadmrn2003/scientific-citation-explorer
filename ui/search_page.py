
"""Search page for Scientific Citation Explorer."""

from __future__ import annotations

import streamlit as st

from services.search_service import SearchService
from models.search_result import SearchResult


STATE_KEY = "sce_search_result"


class SearchPage:
    """Renders the search interface and executes paper searches."""

    def __init__(self, search_service: SearchService) -> None:
        self.search_service = search_service

    def render(self) -> SearchResult | None:
        st.header("Paper Search")
        st.caption(
            "Enter a research topic and choose how many papers to retrieve."
        )

        col_query, col_limit, col_button = st.columns([4, 1.5, 1])

        with col_query:
            query = st.text_input(
                "Research topic",
                value=st.session_state.get("sce_query", ""),
                placeholder="e.g. large language models",
                label_visibility="collapsed",
            )

        with col_limit:
            limit = st.selectbox(
                "Number of papers",
                options=[50, 100, 200, 500, 1000],
                index=1,
            )

        with col_button:
            st.write("")
            search_clicked = st.button(
                "Search",
                use_container_width=True,
            )

        if search_clicked:
            st.session_state["sce_query"] = query
            self._run_search(query, limit)

        result = st.session_state.get(STATE_KEY)

        if result is not None:
            st.success(
                f"Found {result.returned_count} papers "
                f"(of {result.total_count} matches) for "
                f"'{result.query}'."
            )

        return result

    def _run_search(self, query: str, limit: int) -> None:
        query = (query or "").strip()

        if not query:
            st.warning("Please enter a research topic before searching.")
            return

        with st.spinner(
            f"Searching OpenAlex for up to {limit} papers..."
        ):
            try:
                result = self.search_service.search(
                    query=query,
                    limit=limit,
                )
            except Exception as exc:
                st.error(f"Search failed: {self._safe_message(exc)}")
                return

        st.session_state[STATE_KEY] = result

        # Invalidate graph caches when the search result changes.
        st.session_state.pop("sce_external_papers_sig", None)
        st.session_state.pop("sce_external_papers", None)
        st.session_state.pop("sce_graph_cache", None)

    @staticmethod
    def _safe_message(exc: Exception) -> str:
        """Avoid exposing API credentials in error messages."""
        return (
            str(exc).split("api_key")[0].rstrip(": ").strip()
            or "An unexpected error occurred."
        )
