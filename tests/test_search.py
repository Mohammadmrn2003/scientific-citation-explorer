"""Tests for response parsing, Paper construction, deduplication, the search
service, and configuration / API-key handling.

All tests use mocked OpenAlex responses — no live network access.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
import streamlit as st

from api.openalex_client import (
    OpenAlexAPIError,
    OpenAlexAuthError,
    OpenAlexClient,
)
from config.settings import Settings
from models.paper import Paper
from repositories.paper_repository import PaperRepository
from services.search_service import SearchService

from tests.conftest import MockOpenAlexClient, make_work


# ---------------------------------------------------------------------- #
# Paper parsing
# ---------------------------------------------------------------------- #
def test_parse_paper_basic(paper_repository):
    raw = make_work(
        "W1",
        title="Attention Is All You Need",
        authors=["Vaswani", "Shazeer"],
        year=2017,
        cited_by=50000,
        refs=["W2", "W3"],
        doi="https://doi.org/10.5555/3295222.3295349",
    )
    paper = paper_repository.parse_paper(raw)

    assert paper.work_id == "W1"
    assert paper.title == "Attention Is All You Need"
    assert paper.authors == ["Vaswani", "Shazeer"]
    assert paper.publication_year == 2017
    assert paper.citation_count == 50000  # incoming citations
    assert paper.references_count == 2  # outgoing references
    assert paper.doi == "https://doi.org/10.5555/3295222.3295349"
    assert paper.referenced_works == ["W2", "W3"]


def test_parse_paper_id_extracted_from_url(paper_repository):
    raw = make_work("W2741809807", title="Deep Learning")
    paper = paper_repository.parse_paper(raw)
    assert paper.work_id == "W2741809807"
    assert raw["id"].startswith("http")  # raw had a full URL


def test_parse_paper_missing_metadata(paper_repository):
    """Missing fields must be represented as missing, not guessed."""
    raw = {
        "id": "https://openalex.org/W9",
        # title, authorships, year, doi all absent
        "cited_by_count": None,
        "referenced_works_count": None,
    }
    paper = paper_repository.parse_paper(raw)
    assert paper.title == ""
    assert paper.authors == []
    assert paper.publication_year is None
    assert paper.citation_count == 0
    assert paper.references_count == 0
    assert paper.doi is None
    assert paper.referenced_works == []


def test_parse_paper_year_from_publication_date(paper_repository):
    raw = {
        "id": "https://openalex.org/W7",
        "title": "X",
        "publication_date": "2019-06-15",
        "cited_by_count": 1,
        "referenced_works": [],
    }
    paper = paper_repository.parse_paper(raw)
    assert paper.publication_year == 2019


def test_parse_paper_requires_id(paper_repository):
    with pytest.raises(ValueError):
        paper_repository.parse_paper({"id": "", "title": "no id"})


def test_parse_papers_removes_duplicates(paper_repository):
    raw_a = make_work("W1", title="A")
    raw_a_dup = make_work("W1", title="A duplicate")  # same id
    raw_b = make_work("W2", title="B")
    papers = paper_repository.parse_papers([raw_a, raw_a_dup, raw_b])
    assert len(papers) == 2
    assert {p.work_id for p in papers} == {"W1", "W2"}


def test_parse_paper_incomplete_response(paper_repository):
    """A work with only an id should still parse without raising."""
    paper = paper_repository.parse_paper({"id": "https://openalex.org/W42"})
    assert paper.work_id == "W42"
    assert paper.title == ""
    assert paper.citation_count == 0


# ---------------------------------------------------------------------- #
# Paper object construction
# ---------------------------------------------------------------------- #
def test_paper_to_dict_roundtrip():
    paper = Paper(
        work_id="W1",
        title="t",
        authors=["a"],
        publication_year=2020,
        citation_count=5,
        references_count=3,
        doi="https://doi.org/x",
        referenced_works=["W2"],
    )
    d = paper.to_dict()
    assert d["work_id"] == "W1"
    assert d["citation_count"] == 5
    assert d["referenced_works"] == ["W2"]


def test_paper_requires_work_id():
    with pytest.raises(ValueError):
        Paper(work_id="")


def test_paper_count_distinction():
    """citation_count (incoming) != references_count (outgoing)."""
    paper = Paper(
        work_id="W1",
        citation_count=100,
        references_count=25,
        referenced_works=["W2"] * 25,
    )
    assert paper.citation_count == 100
    assert paper.references_count == 25


# ---------------------------------------------------------------------- #
# SearchService
# ---------------------------------------------------------------------- #
def test_search_service_returns_papers_and_total(mock_client, paper_repository):
    mock_client.search_payloads["transformers"] = {
        "meta": {"count": 2},
        "results": [make_work("W1", title="A"), make_work("W2", title="B")],
    }
    service = SearchService(client=mock_client, repository=paper_repository)
    result = service.search("transformers", limit=100)

    assert result.query == "transformers"
    assert result.total_count == 2
    assert len(result.papers) == 2
    assert {p.work_id for p in result.papers} == {"W1", "W2"}


def test_search_service_deduplicates(mock_client, paper_repository):
    mock_client.search_payloads["dup"] = {
        "meta": {"count": 3},
        "results": [
            make_work("W1", title="A"),
            make_work("W1", title="A again"),  # duplicate id
            make_work("W2", title="B"),
        ],
    }
    service = SearchService(client=mock_client, repository=paper_repository)
    result = service.search("dup", limit=100)
    assert len(result.papers) == 2


def test_search_service_respects_limit(mock_client, paper_repository):
    mock_client.search_payloads["limit"] = {
        "meta": {"count": 5},
        "results": [make_work(f"W{i}", title=f"t{i}") for i in range(5)],
    }
    service = SearchService(client=mock_client, repository=paper_repository)
    result = service.search("limit", limit=3)
    assert len(result.papers) == 3


def test_search_service_rejects_empty_query(mock_client, paper_repository):
    service = SearchService(client=mock_client, repository=paper_repository)
    with pytest.raises(ValueError):
        service.search("   ")


def test_search_service_no_results(mock_client, paper_repository):
    service = SearchService(client=mock_client, repository=paper_repository)
    result = service.search("nothing-here", limit=100)
    assert result.papers == []
    assert result.total_count == 0


def test_get_paper_returns_none_when_missing(mock_client, paper_repository):
    repo = PaperRepository(client=mock_client)
    assert repo.get_paper("W999") is None


def test_get_paper_returns_paper_when_present(mock_client, paper_repository):
    mock_client.works_by_id["W5"] = make_work("W5", title="Found")
    paper = paper_repository.get_paper("W5")
    assert paper is not None
    assert paper.work_id == "W5"


# ---------------------------------------------------------------------- #
# API key / configuration handling
# ---------------------------------------------------------------------- #
def test_openalex_client_rejects_missing_key():
    with pytest.raises(ValueError):
        OpenAlexClient(api_key="")


def test_openalex_client_rejects_whitespace_key():
    with pytest.raises(ValueError):
        OpenAlexClient(api_key="   ")


def test_settings_raises_when_secret_missing(monkeypatch):
    monkeypatch.setattr(st, "secrets", {})
    with pytest.raises(RuntimeError):
        Settings.get_openalex_api_key()


def test_settings_raises_when_secret_empty(monkeypatch):
    monkeypatch.setattr(st, "secrets", {"OPENALEX_API_KEY": ""})
    with pytest.raises(RuntimeError):
        Settings.get_openalex_api_key()


def test_settings_returns_key_when_configured(monkeypatch):
    monkeypatch.setattr(st, "secrets", {"OPENALEX_API_KEY": "real-key"})
    assert Settings.get_openalex_api_key() == "real-key"


# ---------------------------------------------------------------------- #
# OpenAlexClient HTTP behaviour (mocked requests.Session)
# ---------------------------------------------------------------------- #
def _mock_response(status_code=200, payload=None, headers=None):
    response = MagicMock()
    response.status_code = status_code
    response.headers = headers or {}
    response.json.return_value = payload if payload is not None else {}
    return response


def test_client_search_works_success(monkeypatch):
    client = OpenAlexClient(api_key="real-key")
    client.session = MagicMock()
    client.session.get.return_value = _mock_response(
        200, {"meta": {"count": 1}, "results": [make_work("W1")]}
    )
    payload = client.search_works("test", per_page=10)
    assert payload["meta"]["count"] == 1
    # Second call should be served from the in-memory cache (no new request).
    client.search_works("test", per_page=10)
    assert client.session.get.call_count == 1


def test_client_raises_auth_error_on_invalid_key_payload(monkeypatch):
    client = OpenAlexClient(api_key="bad-key")
    client.session = MagicMock()
    client.session.get.return_value = _mock_response(
        200,
        {"error": "Invalid or missing API key", "message": "Invalid API key"},
    )
    with pytest.raises(OpenAlexAuthError):
        client.search_works("test")


def test_client_raises_auth_error_on_403(monkeypatch):
    client = OpenAlexClient(api_key="bad-key")
    client.session = MagicMock()
    client.session.get.return_value = _mock_response(403, {"error": "forbidden"})
    with pytest.raises(OpenAlexAuthError):
        client.search_works("test")


def test_client_raises_api_error_on_generic_error(monkeypatch):
    client = OpenAlexClient(api_key="real-key")
    client.session = MagicMock()
    client.session.get.return_value = _mock_response(
        200, {"error": "Something went wrong", "message": "Boom"}
    )
    with pytest.raises(OpenAlexAPIError):
        client.search_works("test")


def test_client_retries_on_429(monkeypatch):
    client = OpenAlexClient(api_key="real-key")
    client.session = MagicMock()
    # First call: rate limited. Second call: success. Backoff is patched out.
    monkeypatch.setattr(
        "api.openalex_client.time.sleep", lambda *_: None
    )
    client.session.get.side_effect = [
        _mock_response(429, {"error": "rate"}, headers={"Retry-After": "0"}),
        _mock_response(
            200, {"meta": {"count": 1}, "results": [make_work("W1")]}
        ),
    ]
    payload = client.search_works("test")
    assert payload["meta"]["count"] == 1
    assert client.session.get.call_count == 2


def test_get_citing_works_uses_cites_filter(mock_client):
    """Citing works are *incoming* citations (works that cite the paper)."""
    mock_client.citing_by_id["W1"] = [
        make_work("WC1", title="Citer"),
        make_work("WC2", title="Another citer"),
    ]
    citers = mock_client.get_citing_works("W1", limit=2)
    assert [c["id"] for c in citers] == [
        "https://openalex.org/WC1",
        "https://openalex.org/WC2",
    ]


def test_get_works_by_ids_dedupes(monkeypatch):
    """The real client de-duplicates input IDs and output works."""
    client = OpenAlexClient(api_key="real-key")
    client.session = MagicMock()

    def fake_get(url, params=None, timeout=None):
        # Input dedup: the filter must list each id exactly once.
        flt = params.get("filter", "")
        assert flt.count("W1") == 1
        assert flt.count("W2") == 1
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.json.return_value = {
            "meta": {"count": 2},
            "results": [make_work("W1", title="A"), make_work("W2", title="B")],
        }
        return resp

    client.session.get.side_effect = fake_get
    works = client.get_works_by_ids(["W1", "W2", "W1", "W1"])
    ids = [w["id"].rsplit("/", 1)[-1] for w in works]
    assert ids == ["W1", "W2"]
    assert client.session.get.call_count == 1
