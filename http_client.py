"""Shared HTTP session for SearchArticle.

Centralizes the ``User-Agent`` so every academic API receives consistent,
identifiable traffic — good etiquette for OpenAlex/Crossref-style services
that reward `mailto=` users with higher rate limits.

The session is cached at module level; importing this module repeatedly
does not create new sessions.
"""

from __future__ import annotations

import logging
from typing import Optional

import requests

APP_VERSION = "1.1.0"

logger = logging.getLogger(__name__)

_session: Optional[requests.Session] = None


def build_user_agent(email: str) -> str:
    contact = f" (mailto:{email})" if email else ""
    return f"SearchArticle/{APP_VERSION}{contact}"


def get_session(email: str) -> requests.Session:
    """Return a module-level :class:`requests.Session` with a polite UA."""
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({"User-Agent": build_user_agent(email)})
        logger.debug("Initialized HTTP session")
    return _session
