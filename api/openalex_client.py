"""The OpenAlex API client.

:class:`OpenAlexClient` has a single responsibility: communicate with the
OpenAlex REST API. It performs no parsing into domain objects, no caching to
the database, and no graph logic. Those concerns live in the repository,
service, and network layers respectively.

Authentication
--------------
The API key is injected through the constructor and attached to **every**
request as the ``api_key`` query parameter. The key is never printed, logged,
or included in error messages surfaced to the user.

Reliability
-----------
* Every request uses an HTTP timeout.
* Transient failures (HTTP 429 rate limits, 5xx server errors) are retried with
  exponential backoff.
* HTTP 401 / 403 raise a clear authentication error.
* Responses are validated: an OpenAlex error payload (returned with HTTP 200 on
  some endpoints) is detected and raised as a :class:`OpenAlexAPIError`.
* A small in-memory response cache prevents duplicate idempotent GET requests
  within the lifetime of the client.
"""

from __future__ import annotations

import time
from typing import Any

import requests


class OpenAlexAPIError(RuntimeError):
    """Raised when the OpenAlex API returns an error or unusable response."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class OpenAlexAuthError(OpenAlexAPIError):
    """Raised on HTTP 401 / 403 — the API key is missing or invalid."""


class OpenAlexClient:
    """Thin, authenticated wrapper around the OpenAlex ``/works`` endpoints."""

    BASE_URL = "https://api.openalex.org/works"
    DEFAULT_TIMEOUT = 30  # seconds
    MAX_RETRIES = 3
    MAX_PER_PAGE = 200  # OpenAlex hard cap per page.

    def __init__(
        self,
        api_key: str,
        timeout: int = DEFAULT_TIMEOUT,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        if not api_key or not str(api_key).strip():
            raise ValueError("OpenAlex API key is missing.")

        self.api_key = str(api_key).strip()
        self.timeout = timeout
        self.max_retries = max(1, int(max_retries))
        self.session = requests.Session()
        # A polite, descriptive user agent (no credentials).
        self.session.headers.update(
            {
                "User-Agent": "ScientificCitationExplorer/1.0 "
                "(+https://openalex.org)"
            }
        )
        # In-memory cache for idempotent GETs: key -> parsed JSON.
        self._cache: dict[str, Any] = {}

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    def _authenticated_params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        """Return a copy of ``params`` with the API key attached."""
        merged: dict[str, Any] = dict(params or {})
        merged["api_key"] = self.api_key
        return merged

    def _cache_key(self, url: str, params: dict[str, Any]) -> str:
        """Build a stable cache key from the URL and (sorted) params."""
        sorted_params = "&".join(f"{k}={params[k]}" for k in sorted(params))
        return f"{url}?{sorted_params}"

    def _request(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        use_cache: bool = True,
    ) -> Any:
        """Perform a single authenticated GET with retries and validation.

        Parameters
        ----------
        url:
            Full URL to request.
        params:
            Query parameters (the API key is added automatically).
        use_cache:
            Whether to consult / populate the in-memory response cache.
        """
        full_params = self._authenticated_params(params)
        cache_key = self._cache_key(url, full_params)
        if use_cache and cache_key in self._cache:
            return self._cache[cache_key]

        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.session.get(
                    url, params=full_params, timeout=self.timeout
                )
            except requests.RequestException as exc:
                # Network-level error: retry, it may be transient.
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self._backoff(attempt))
                    continue
                raise OpenAlexAPIError(
                    "Network error while contacting OpenAlex."
                ) from exc

            status = response.status_code

            if status in (401, 403):
                # Authentication failure — never include the key in the message.
                raise OpenAlexAuthError(
                    "OpenAlex rejected the request: the API key is missing "
                    "or invalid. Check .streamlit/secrets.toml.",
                    status_code=status,
                )

            if status == 429:
                # Rate limited: honour Retry-After when available.
                retry_after = self._parse_retry_after(response)
                last_exc = OpenAlexAPIError(
                    "OpenAlex rate limit exceeded.", status_code=status
                )
                if attempt < self.max_retries:
                    time.sleep(retry_after if retry_after else self._backoff(attempt))
                    continue
                raise last_exc

            if 500 <= status < 600:
                # Server error — retry with backoff.
                last_exc = OpenAlexAPIError(
                    f"OpenAlex server error (HTTP {status}).",
                    status_code=status,
                )
                if attempt < self.max_retries:
                    time.sleep(self._backoff(attempt))
                    continue
                raise last_exc

            if status >= 400:
                raise OpenAlexAPIError(
                    f"OpenAlex request failed (HTTP {status}).",
                    status_code=status,
                )

            # HTTP 200 — still validate the payload, because OpenAlex sometimes
            # returns an error object with a 200 status.
            try:
                payload = response.json()
            except ValueError as exc:
                raise OpenAlexAPIError(
                    "OpenAlex returned a non-JSON response.", status_code=status
                ) from exc

            if isinstance(payload, dict) and "error" in payload:
                # Detect the "Invalid or missing API key" style payload.
                message = str(payload.get("message") or payload.get("error"))
                lowered = message.lower()
                if "api key" in lowered and (
                    "invalid" in lowered or "missing" in lowered
                ):
                    raise OpenAlexAuthError(
                        "OpenAlex reports the API key is invalid or missing. "
                        "Check .streamlit/secrets.toml.",
                        status_code=status,
                    )
                raise OpenAlexAPIError(
                    f"OpenAlex API error: {message}", status_code=status
                )

            if use_cache:
                self._cache[cache_key] = payload
            return payload

        # Should be unreachable, but keep the type checker happy.
        raise last_exc if last_exc else OpenAlexAPIError("Unknown OpenAlex error.")

    @staticmethod
    def _backoff(attempt: int) -> float:
        """Exponential backoff in seconds: 0.5, 1.0, 2.0, ..."""
        return 0.5 * (2 ** (attempt - 1))

    @staticmethod
    def _parse_retry_after(response: requests.Response) -> float | None:
        """Return the ``Retry-After`` header value in seconds, if present."""
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _results(payload: Any) -> list[dict[str, Any]]:
        """Safely extract the ``results`` list from an OpenAlex list payload."""
        if isinstance(payload, dict):
            results = payload.get("results")
            if isinstance(results, list):
                return results
        return []

    @staticmethod
    def _total_count(payload: Any) -> int:
        """Safely extract the total result count reported by OpenAlex."""
        if isinstance(payload, dict):
            meta = payload.get("meta")
            if isinstance(meta, dict):
                try:
                    return int(meta.get("count") or 0)
                except (TypeError, ValueError):
                    return 0
        return 0

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def search_works(
        self,
        query: str,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """Search OpenAlex works for ``query``.

        Returns the raw OpenAlex list payload (a dict with ``meta`` and
        ``results``). Pagination is controlled by ``page`` / ``per_page``.
        """
        if not query or not str(query).strip():
            raise ValueError("Search query must be a non-empty string.")

        page = max(1, int(page))
        per_page = max(1, min(int(per_page), self.MAX_PER_PAGE))

        params = {
            "search": str(query).strip(),
            "per_page": per_page,
            "page": page,
        }
        payload = self._request(self.BASE_URL, params=params)
        # Always return a dict-shaped payload for downstream consumers.
        if not isinstance(payload, dict):
            return {"meta": {"count": 0}, "results": []}
        return payload

    def get_work(self, work_id: str) -> dict[str, Any]:
        """Fetch a single work by its OpenAlex ID (e.g. ``W1234567890``)."""
        if not work_id or not str(work_id).strip():
            raise ValueError("work_id must be a non-empty string.")

        work_id = str(work_id).strip()
        # Accept either the bare ID or the full https://openalex.org/W... URL.
        if work_id.startswith("http"):
            url = work_id
            # Replace the web host with the API host if needed.
            url = url.replace("https://openalex.org/", f"{self.BASE_URL}/")
        else:
            url = f"{self.BASE_URL}/{work_id}"

        payload = self._request(url)
        if not isinstance(payload, dict):
            raise OpenAlexAPIError("OpenAlex returned an unexpected work payload.")
        return payload

    def get_works_by_ids(self, work_ids: list[str]) -> list[dict[str, Any]]:
        """Fetch multiple works by their OpenAlex IDs in (a) batched request(s).

        Uses the ``filter=openalex_id:W1|W2|...`` parameter and paginates
        internally so that any number of IDs can be resolved. Duplicate IDs in
        the input are de-duplicated before the request is made.
        """
        if not work_ids:
            return []

        # Normalise and de-duplicate while preserving order.
        seen: set[str] = set()
        unique_ids: list[str] = []
        for wid in work_ids:
            if not wid:
                continue
            wid = str(wid).strip()
            # Strip a leading URL prefix to keep the filter value clean.
            if wid.startswith("https://openalex.org/"):
                wid = wid.rsplit("/", 1)[-1]
            if wid and wid not in seen:
                seen.add(wid)
                unique_ids.append(wid)

        if not unique_ids:
            return []

        collected: list[dict[str, Any]] = []
        page = 1
        while len(collected) < len(unique_ids):
            params = {
                "filter": "openalex_id:" + "|".join(unique_ids),
                "per_page": self.MAX_PER_PAGE,
                "page": page,
            }
            payload = self._request(self.BASE_URL, params=params)
            results = self._results(payload)
            if not results:
                break
            collected.extend(r for r in results if isinstance(r, dict))
            if len(results) < self.MAX_PER_PAGE:
                break
            page += 1

        # De-duplicate by OpenAlex id in case the API returns overlaps.
        deduped: list[dict[str, Any]] = []
        known: set[str] = set()
        for work in collected:
            wid = str(work.get("id", "")).rsplit("/", 1)[-1]
            if wid and wid not in known:
                known.add(wid)
                deduped.append(work)
        return deduped

    def get_citing_works(self, work_id: str, limit: int = 20) -> list[dict[str, Any]]:
        """Return up to ``limit`` works that cite ``work_id``.

        These are *incoming* citations: works whose reference list includes
        ``work_id`` (OpenAlex ``filter=cites:<work_id>``).
        """
        if not work_id or not str(work_id).strip():
            raise ValueError("work_id must be a non-empty string.")

        work_id = str(work_id).strip()
        if work_id.startswith("https://openalex.org/"):
            work_id = work_id.rsplit("/", 1)[-1]

        limit = max(1, min(int(limit), 200))

        collected: list[dict[str, Any]] = []
        page = 1
        per_page = min(limit, self.MAX_PER_PAGE)
        while len(collected) < limit:
            params = {
                "filter": f"cites:{work_id}",
                "per_page": per_page,
                "page": page,
            }
            payload = self._request(self.BASE_URL, params=params)
            results = self._results(payload)
            if not results:
                break
            collected.extend(r for r in results if isinstance(r, dict))
            if len(results) < per_page:
                break
            page += 1

        return collected[:limit]
