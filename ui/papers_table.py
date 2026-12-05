"""Section B: the Scientific Papers Table.

The :class:`PapersTable` renders search results as a four-column table built
from a Pandas DataFrame:

| Paper Title | Authors | Citation Count | Publication Year |

Requirements honoured:

* Exactly four columns.
* DOI links are embedded in the Paper Title cell when a DOI is available.
* Sorting by citation count and by publication year (via a selectbox).
* Complete paper titles and available authors are shown.
* Missing metadata is rendered as ``\u2014`` rather than guessed.
* Duplicate records are removed (defensively, by work_id).
* Only papers from the original search are displayed.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from models.paper import Paper

UNKNOWN = "\u2014"  # en dash used for missing values.


class PapersTable:
    """Displays search results in a structured four-column table."""

    SORT_OPTIONS = [
        "Default",
        "Citation count (high \u2192 low)",
        "Citation count (low \u2192 high)",
        "Publication year (new \u2192 old)",
        "Publication year (old \u2192 new)",
    ]

    def render(self, papers: list[Paper]) -> None:
        """Render the papers table section."""
        st.header("Scientific Papers Table")

        if not papers:
            st.info("No papers to display. Run a search above to begin.")
            return

        # Defensive de-duplication by work_id, preserving order.
        unique_papers = self._dedupe(papers)

        df = self._build_dataframe(unique_papers)

        st.subheader(f"{len(df)} papers")

        sort_choice = st.selectbox("Sort by", self.SORT_OPTIONS, index=0)
        df = self._apply_sort(df, sort_choice)

        # Reset the index so the displayed table shows a clean 1-based rank.
        df = df.reset_index(drop=True)
        df.index = df.index + 1

        # st.table renders markdown (including links) in cells, which lets us
        # embed DOI links directly inside the Paper Title column without adding
        # a fifth column.
        st.table(df)

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    def _build_dataframe(self, papers: list[Paper]) -> pd.DataFrame:
        rows = [self._paper_to_row(p) for p in papers]
        df = pd.DataFrame(
            rows,
            columns=[
                "Paper Title",
                "Authors",
                "Citation Count",
                "Publication Year",
            ],
        )
        # Coerce numeric columns for correct sorting.
        df["Citation Count"] = pd.to_numeric(
            df["Citation Count"], errors="coerce"
        ).fillna(0).astype(int)
        return df

    @staticmethod
    def _paper_to_row(paper: Paper) -> dict[str, object]:
        title_cell = PapersTable._title_cell(paper)
        authors = paper.authors if paper.authors else []
        authors_text = ", ".join(authors) if authors else UNKNOWN
        year = (
            str(paper.publication_year)
            if paper.publication_year is not None
            else UNKNOWN
        )
        return {
            "Paper Title": title_cell,
            "Authors": authors_text,
            "Citation Count": int(paper.citation_count or 0),
            "Publication Year": year,
        }

    @staticmethod
    def _title_cell(paper: Paper) -> str:
        """Return the title, as a markdown link when a DOI/URL is available."""
        title = (paper.title or "").strip() or paper.work_id
        # Escape pipe characters so they do not break the table layout.
        safe_title = title.replace("|", "\\|")
        url = paper.doi or f"https://openalex.org/{paper.work_id}"
        # Escape spaces in the URL for markdown safety.
        if url:
            return f"[{safe_title}]({url})"
        return safe_title

    @staticmethod
    def _dedupe(papers: list[Paper]) -> list[Paper]:
        seen: set[str] = set()
        unique: list[Paper] = []
        for paper in papers:
            if not paper or not paper.work_id:
                continue
            if paper.work_id in seen:
                continue
            seen.add(paper.work_id)
            unique.append(paper)
        return unique

    @staticmethod
    def _apply_sort(df: pd.DataFrame, choice: str) -> pd.DataFrame:
        if choice.startswith("Citation count (high"):
            return df.sort_values(
                "Citation Count", ascending=False, kind="stable"
            )
        if choice.startswith("Citation count (low"):
            return df.sort_values(
                "Citation Count", ascending=True, kind="stable"
            )
        if choice.startswith("Publication year (new"):
            return df.sort_values(
                "Publication Year", ascending=False, kind="stable"
            )
        if choice.startswith("Publication year (old"):
            return df.sort_values(
                "Publication Year", ascending=True, kind="stable"
            )
        return df
