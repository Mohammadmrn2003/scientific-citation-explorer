"""The :class:`CitationRepository`.

Responsibility: extract and verify citation relationships between
:class:`Paper` objects using **only** the ``referenced_works`` data that
OpenAlex provides on each work.

A citation edge ``(A, B)`` means "paper A cites paper B". Edges are produced
exclusively when the cited work ID actually appears among the papers under
consideration — never from title, author, or topic similarity.
"""

from __future__ import annotations

from models.paper import Paper


class CitationRepository:
    """Extracts verified citation relationships from :class:`Paper` objects."""

    def get_references(self, paper: Paper) -> list[str]:
        """Return the de-duplicated OpenAlex IDs cited by ``paper``.

        These are *outgoing* references (papers that ``paper`` cites), taken
        directly from ``paper.referenced_works``.
        """
        if not paper or not paper.referenced_works:
            return []
        seen: set[str] = set()
        ordered: list[str] = []
        for wid in paper.referenced_works:
            if not wid:
                continue
            wid = str(wid).strip()
            if wid.startswith("https://openalex.org/"):
                wid = wid.rsplit("/", 1)[-1]
            if wid and wid not in seen:
                seen.add(wid)
                ordered.append(wid)
        return ordered

    def get_citations_between(
        self, papers: list[Paper]
    ) -> list[tuple[str, str]]:
        """Return verified ``(citing_id, cited_id)`` edges among ``papers``.

        For every paper ``A`` whose ``referenced_works`` contains the work ID of
        another paper ``B`` present in ``papers``, the edge ``(A, B)`` is
        emitted. The result is de-duplicated and ordered deterministically.
        """
        if not papers:
            return []

        # Map of work_id -> Paper for O(1) membership checks.
        id_index: dict[str, Paper] = {}
        for paper in papers:
            if paper and paper.work_id:
                id_index.setdefault(paper.work_id, paper)

        edges: set[tuple[str, str]] = set()
        for paper in papers:
            if not paper:
                continue
            citing_id = paper.work_id
            for ref_id in self.get_references(paper):
                # Only keep edges whose target is actually in the set. This is
                # the verification step — no fabricated relationships.
                if ref_id == citing_id:
                    continue  # A paper cannot cite itself.
                if ref_id in id_index:
                    edges.add((citing_id, ref_id))

        # Deterministic ordering by (source, target).
        return sorted(edges, key=lambda edge: (edge[0], edge[1]))
