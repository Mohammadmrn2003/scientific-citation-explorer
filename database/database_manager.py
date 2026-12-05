"""The :class:`DatabaseManager`.

Responsibility: local persistence / caching of papers and verified citation
edges using SQLite. It exposes no user-facing functionality and is injected
into the services that benefit from caching.

Each method opens a short-lived connection (with ``check_same_thread=False``),
so the manager is safe to use from Streamlit's rerun model without holding a
long-lived connection object across threads.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any

from models.paper import Paper


class DatabaseManager:
    """SQLite-backed local cache for papers and citations."""

    DEFAULT_DB_PATH = "citation_cache.db"

    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self.initialize()

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def initialize(self) -> None:
        """Create the schema if it does not already exist."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS papers (
                    work_id              TEXT PRIMARY KEY,
                    title                TEXT,
                    authors              TEXT,
                    publication_year     INTEGER,
                    citation_count       INTEGER,
                    references_count     INTEGER,
                    doi                  TEXT,
                    referenced_works     TEXT
                );

                CREATE TABLE IF NOT EXISTS citations (
                    source TEXT NOT NULL,
                    target TEXT NOT NULL,
                    PRIMARY KEY (source, target)
                );
                """
            )
            conn.commit()

    # ------------------------------------------------------------------ #
    # Papers
    # ------------------------------------------------------------------ #
    def save_papers(self, papers: list[Paper]) -> None:
        """Insert or update the given papers (keyed by ``work_id``)."""
        if not papers:
            return
        rows = [self._paper_to_row(p) for p in papers if p and p.work_id]
        if not rows:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO papers (
                    work_id, title, authors, publication_year,
                    citation_count, references_count, doi, referenced_works
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

    def get_paper(self, work_id: str) -> Paper | None:
        """Return a cached :class:`Paper` by ID, or ``None`` if absent."""
        if not work_id:
            return None
        with self._connect() as conn:
            cursor = conn.execute(
                "SELECT work_id, title, authors, publication_year, "
                "citation_count, references_count, doi, referenced_works "
                "FROM papers WHERE work_id = ?",
                (str(work_id),),
            )
            row = cursor.fetchone()
        if not row:
            return None
        return self._row_to_paper(row)

    # ------------------------------------------------------------------ #
    # Citations
    # ------------------------------------------------------------------ #
    def save_citations(self, citations: list[tuple[str, str]]) -> None:
        """Insert or update verified ``(source, target)`` citation edges."""
        if not citations:
            return
        clean = []
        seen: set[tuple[str, str]] = set()
        for source, target in citations:
            if not source or not target or source == target:
                continue
            pair = (str(source), str(target))
            if pair in seen:
                continue
            seen.add(pair)
            clean.append(pair)
        if not clean:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO citations (source, target) VALUES (?, ?)",
                clean,
            )
            conn.commit()

    def get_citations(self) -> list[tuple[str, str]]:
        """Return all cached citation edges."""
        with self._connect() as conn:
            cursor = conn.execute("SELECT source, target FROM citations")
            return [(row[0], row[1]) for row in cursor.fetchall()]

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    def _connect(self) -> sqlite3.Connection:
        """Open a short-lived connection."""
        return sqlite3.connect(self.db_path, check_same_thread=False)

    @staticmethod
    def _paper_to_row(paper: Paper) -> tuple[Any, ...]:
        return (
            paper.work_id,
            paper.title,
            json.dumps(paper.authors, ensure_ascii=False),
            paper.publication_year,
            int(paper.citation_count or 0),
            int(paper.references_count or 0),
            paper.doi,
            json.dumps(paper.referenced_works, ensure_ascii=False),
        )

    @staticmethod
    def _row_to_paper(row: tuple[Any, ...]) -> Paper:
        (
            work_id,
            title,
            authors_json,
            publication_year,
            citation_count,
            references_count,
            doi,
            referenced_json,
        ) = row
        try:
            authors = json.loads(authors_json) if authors_json else []
        except (TypeError, ValueError):
            authors = []
        try:
            referenced_works = (
                json.loads(referenced_json) if referenced_json else []
            )
        except (TypeError, ValueError):
            referenced_works = []
        return Paper(
            work_id=str(work_id),
            title=str(title or ""),
            authors=authors,
            publication_year=publication_year,
            citation_count=int(citation_count or 0),
            references_count=int(references_count or 0),
            doi=doi,
            referenced_works=referenced_works,
        )
