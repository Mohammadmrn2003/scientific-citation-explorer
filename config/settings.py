"""Application configuration management.

This module centralises access to runtime configuration values. The only
piece of sensitive configuration used by the Scientific Citation Explorer is
the OpenAlex API key, which is read from Streamlit's encrypted secrets store
(``.streamlit/secrets.toml``).

Design notes
------------
* The API key is **never** hardcoded, logged, embedded in URLs shown to the
  user, or included in error messages.
* The class follows the Single Responsibility Principle: it only knows how to
  retrieve and validate configuration values.
* A clear :class:`RuntimeError` is raised whenever the key is missing or empty
  so that calling code can surface a precise message to the user.
"""

from __future__ import annotations

import streamlit as st


class Settings:
    """Provides access to application configuration values.

    The class is intentionally stateless: every accessor is a static method so
    that configuration can be consumed from anywhere without instantiation.
    """

    # Name of the secret that holds the OpenAlex API key inside
    # ``.streamlit/secrets.toml``.
    OPENALEX_API_KEY_SECRET = "OPENALEX_API_KEY"

    @staticmethod
    def get_openalex_api_key() -> str:
        """Return the configured OpenAlex API key.

        Raises
        ------
        RuntimeError
            If the secrets store is unavailable, the key is absent, or the key
            is an empty string.
        """
        try:
            api_key = st.secrets[Settings.OPENALEX_API_KEY_SECRET]
        except Exception:
            raise RuntimeError(
                "OpenAlex API key is not configured. "
                "Add OPENALEX_API_KEY to .streamlit/secrets.toml "
                "(see secrets.toml.example)."
            )

        if not api_key or not str(api_key).strip():
            raise RuntimeError("OpenAlex API key is empty.")

        return str(api_key).strip()

    @staticmethod
    def is_openalex_api_key_configured() -> bool:
        """Return ``True`` when a non-empty API key is available.

        This is a convenience helper used by the UI to decide whether to show a
        configuration warning instead of attempting a request that is bound to
        fail. It never raises.
        """
        try:
            Settings.get_openalex_api_key()
            return True
        except RuntimeError:
            return False
