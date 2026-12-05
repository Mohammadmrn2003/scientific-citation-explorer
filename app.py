
"""Scientific Citation Explorer — application entry point."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import streamlit as st

_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from api.openalex_client import OpenAlexClient
from config.settings import Settings
from database.database_manager import DatabaseManager
from network.network_builder import NetworkBuilder
from network.network_filter import NetworkFilter
from repositories.citation_repository import CitationRepository
from repositories.paper_repository import PaperRepository
from services.citation_service import CitationService
from services.search_service import SearchService
from ui.citation_graph import CitationGraphView
from ui.papers_table import PapersTable
from ui.search_page import SearchPage, STATE_KEY
from visualization.graph_visualizer import GraphVisualizer


DB_PATH = os.path.join(_PROJECT_ROOT, "citation_cache.db")


@dataclass
class ApplicationContainer:
    search_page: SearchPage
    papers_table: PapersTable
    citation_graph: CitationGraphView


@st.cache_resource
def build_application(
    api_key: str,
    db_path: str,
) -> ApplicationContainer:

    database = DatabaseManager(db_path=db_path)

    client = OpenAlexClient(api_key=api_key)

    paper_repository = PaperRepository(client=client)
    citation_repository = CitationRepository()

    search_service = SearchService(
        client=client,
        repository=paper_repository,
        database=database,
    )

    citation_service = CitationService(
        client=client,
        paper_repository=paper_repository,
        citation_repository=citation_repository,
        database=database,
    )

    network_builder = NetworkBuilder(
        citation_repository=citation_repository
    )

    network_filter = NetworkFilter()
    graph_visualizer = GraphVisualizer()

    search_page = SearchPage(
        search_service=search_service
    )

    papers_table = PapersTable()

    citation_graph = CitationGraphView(
        citation_service=citation_service,
        network_builder=network_builder,
        network_filter=network_filter,
        graph_visualizer=graph_visualizer,
    )

    return ApplicationContainer(
        search_page=search_page,
        papers_table=papers_table,
        citation_graph=citation_graph,
    )


def render_configuration_error(message: str) -> None:
    st.title("Scientific Citation Explorer")
    st.error(message)

    st.subheader("How to configure the OpenAlex API key")

    st.markdown(
        """
1. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`.
2. Replace the placeholder with your real OpenAlex API key.
3. Restart the application.
        """
    )


def main() -> None:

    st.set_page_config(
        page_title="Scientific Citation Explorer",
        page_icon="📚",
        layout="wide",
    )

    st.title("Scientific Citation Explorer")

    st.caption(
        "Search scientific papers and explore their citation relationships."
    )

    # Load OpenAlex API configuration.
    try:
        api_key = Settings.get_openalex_api_key()

    except RuntimeError as exc:
        render_configuration_error(str(exc))
        return

    # Initialize application services and components.
    app = build_application(
        api_key=api_key,
        db_path=DB_PATH,
    )

    # Sidebar navigation.
    selected_page = st.sidebar.radio(
        "Navigation",
        [
            "Paper Search",
            "Scientific Papers",
            "Citation Network",
        ],
    )

    # Page 1: Paper Search.
    if selected_page == "Paper Search":

        result = app.search_page.render()

        if result is not None:

            if result.papers:
                st.success(
                    f"{result.returned_count} papers found. "
                    "Open Scientific Papers to view the results."
                )

            else:
                st.warning(
                    "No papers found. Try a different research topic."
                )

    # Retrieve search results using the shared state key.
    result = st.session_state.get(STATE_KEY)

    papers = result.papers if result is not None else []

    # Page 2: Scientific Papers.
    if selected_page == "Scientific Papers":

        st.header("Scientific Papers")

        if papers:
            app.papers_table.render(papers)

        else:
            st.info(
                "No search results available. "
                "Go to Paper Search and search for a research topic first."
            )

    # Page 3: Citation Network.
    elif selected_page == "Citation Network":

        st.header("Citation Network")

        if papers:
            app.citation_graph.render(papers)

        else:
            st.info(
                "No papers available. "
                "Search for papers before opening the citation network."
            )


if __name__ == "__main__":
    main()
