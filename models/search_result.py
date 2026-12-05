"""The :class:`SearchResult` data model.

A :class:`SearchResult` bundles the original query, the :class:`Paper` objects
retrieved, and the total number of matches reported by OpenAlex. Like
:class:`Paper`, it is a pure data container with no I/O or business logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from models.paper import Paper


@dataclass
class SearchResult:
    """The outcome of a paper search operation."""

    query: str
    papers: list[Paper] = field(default_factory=list)
    total_count: int = 0

    def __post_init__(self) -> None:
        """Normalise container fields after construction."""
        self.query = self.query if self.query is not None else ""
        self.papers = list(self.papers) if self.papers else []
        try:
            self.total_count = int(self.total_count or 0)
        except (TypeError, ValueError):
            self.total_count = 0

    @property
    def returned_count(self) -> int:
        """Number of :class:`Paper` objects actually returned (<= total_count)."""
        return len(self.papers)
