"""The :class:`Paper` data model.

A ``Paper`` is the in-memory representation of a single scientific work as
returned by the OpenAlex API. It is a pure data object: it holds metadata and
knows how to serialise itself, but it performs no I/O and contains no business
logic.

Attribute semantics (mirrors OpenAlex field naming, kept distinct on purpose):

* ``work_id``           — unique OpenAlex identifier, e.g. ``"W1234567890"``.
* ``title``             — full title of the work.
* ``authors``           — list of author display names.
* ``publication_year``  — year of publication, ``None`` when unknown.
* ``citation_count``    — number of **incoming** citations received
                          (OpenAlex ``cited_by_count``).
* ``references_count``  — number of **outgoing** references made by this work
                          (OpenAlex ``referenced_works_count``).
* ``doi``               — DOI URL / string, ``None`` when absent.
* ``referenced_works``  — OpenAlex IDs of the papers cited **by** this work
                          (OpenAlex ``referenced_works``).

Incoming citations (``citation_count``) and outgoing references
(``references_count`` / ``referenced_works``) must never be confused.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Paper:
    """A scientific paper with the metadata required by the application."""

    work_id: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    publication_year: int | None = None
    citation_count: int = 0
    references_count: int = 0
    doi: str | None = None
    referenced_works: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Normalise fields after construction so equality is predictable."""
        # A Paper is meaningless without an identifier.
        if not self.work_id or not str(self.work_id).strip():
            raise ValueError("Paper.work_id must be a non-empty string.")

        # Defensive coercion: ensure counts are ints and lists are lists, which
        # keeps downstream Pandas / NetworkX operations consistent regardless
        # of how the object was constructed.
        self.citation_count = int(self.citation_count or 0)
        self.references_count = int(self.references_count or 0)
        self.authors = list(self.authors) if self.authors else []
        self.referenced_works = (
            list(self.referenced_works) if self.referenced_works else []
        )
        self.title = self.title if self.title is not None else ""
        if self.publication_year is not None:
            try:
                self.publication_year = int(self.publication_year)
            except (TypeError, ValueError):
                self.publication_year = None
        self.doi = self.doi if self.doi else None

    def to_dict(self) -> dict[str, Any]:
        """Return a plain ``dict`` representation suitable for caching / tables."""
        return {
            "work_id": self.work_id,
            "title": self.title,
            "authors": list(self.authors),
            "publication_year": self.publication_year,
            "citation_count": self.citation_count,
            "references_count": self.references_count,
            "doi": self.doi,
            "referenced_works": list(self.referenced_works),
        }

    @property
    def short_label(self) -> str:
        """A short, human-readable label used for graph node display."""
        title = (self.title or "").strip()
        if len(title) > 60:
            title = title[:57].rstrip() + "..."
        return title or self.work_id
