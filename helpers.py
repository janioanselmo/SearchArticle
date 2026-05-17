"""Pure helpers used by the SearchArticle UI.

This module has zero side-effects and zero network dependencies, so it can
be unit-tested without spinning up a Tk root or hitting external APIs.

Anything that talks to the network lives in ``http_client.py``; anything
that builds the GUI lives in ``searchArticle.py``.
"""

from __future__ import annotations

import re
from typing import Optional


# =========================
# CLEANUP HELPERS
# =========================
def first(value, default: str = "") -> str:
    """Return the first useful value from API fields that may be lists."""
    if isinstance(value, list):
        return value[0] if value else default
    return value or default


def clean_doi(doi: str) -> str:
    """Normalize DOI values for export and PDF lookup.

    Strips a ``https://doi.org/`` prefix, takes the first whitespace-separated
    token, and returns an empty string for falsy input.
    """
    value = str(doi or "").strip()
    if not value:
        return ""
    parts = value.split()
    if not parts:
        return ""
    return parts[0].removeprefix("https://doi.org/")


def safe_year(value) -> Optional[int]:
    """Convert a year-like value to ``int`` when possible."""
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


# =========================
# FILTERING / KEYS
# =========================
def year_matches(year, year_from=None, year_to=None) -> bool:
    """Return True when ``year`` falls inside the given range (inclusive)."""
    parsed = safe_year(year)
    if year_from and parsed and parsed < int(year_from):
        return False
    if year_to and parsed and parsed > int(year_to):
        return False
    return True


def generate_bib_key(entry: dict) -> str:
    """BibTeX key from author last name, year and first title word."""
    author_field = entry.get("author", "")
    last_author = (
        author_field.split(",")[0].split()[-1] if author_field else "Author"
    )
    year = entry.get("year") or ""
    title_field = entry.get("title") or ""
    first_word = title_field.split()[0] if title_field.split() else "Untitled"
    return re.sub(r"\W+", "", f"{last_author}{year}{first_word}")


def safe_pdf_filename(article: dict) -> str:
    """Return a filesystem-safe filename derived from the article title."""
    title = re.sub(r"[^\w\s.-]", "", article.get("title", "")).strip()
    title = re.sub(r"\s+", "_", title)[:90] or "article"
    return f"{title}.pdf"


# =========================
# DEDUPE
# =========================
def dedupe_results(data: list[dict]) -> list[dict]:
    """Drop duplicates by DOI when present, else by normalized title."""
    seen: set[str] = set()
    unique: list[dict] = []
    for article in data:
        doi = clean_doi(article.get("doi"))
        key = doi.lower() if doi else re.sub(r"\W+", "", article.get("title", "").lower())
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(article)
    return unique


# =========================
# ARTICLE FACTORY
# =========================
def build_article(
    title: str = "",
    author: str = "",
    doi: str = "",
    year="",
    url: str = "",
    source: str = "",
    pdf_url: str = "",
) -> dict:
    """Normalize a search result into the shape used across the app."""
    return {
        "title": title or "",
        "author": author or "",
        "doi": clean_doi(doi),
        "year": year or "",
        "url": url or "",
        "source": source,
        "pdf_url": pdf_url or "",
    }


# =========================
# SOURCE-SPECIFIC EXTRACTION
# =========================
def crossref_year(item: dict):
    """Pick the most reliable year out of Crossref's nested date fields.

    The previous implementation defaulted to ``[[None]]`` and only checked
    ``parts[0]``, which is *truthy* (a non-empty list ``[None]``). When
    ``published-print`` was absent but ``published-online`` had the year,
    the function returned ``None`` instead of falling through. The check is
    now explicit on the first element of the first parts entry.
    """
    for key in ("published-print", "published-online", "published"):
        parts = item.get(key, {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0] is not None:
            return parts[0][0]
    return ""


def crossref_pdf_url(item: dict) -> str:
    """First entry in Crossref's ``link`` array that looks like a PDF."""
    for link in item.get("link", []) or []:
        content_type = (link.get("content-type") or "").lower()
        url = link.get("URL", "")
        if "pdf" in content_type or url.lower().endswith(".pdf"):
            return url
    return ""


def first_pdf_link(links: list) -> str:
    """First PDF-looking URL in a list of heterogeneous link records.

    Different APIs name the type field differently (``documentStyle``,
    ``type``, ``contentType``), so we check them all.
    """
    for link in links or []:
        url = link.get("url", "")
        document_style = (
            link.get("documentStyle")
            or link.get("type")
            or link.get("contentType")
            or ""
        ).lower()
        if url and ("pdf" in document_style or url.lower().endswith(".pdf")):
            return url
    return ""


def identifier_value(identifiers: list, identifier_type: str) -> str:
    """Return the identifier whose ``type`` matches (case-insensitive)."""
    for identifier in identifiers or []:
        if identifier.get("type", "").lower() == identifier_type:
            return identifier.get("id", "")
    return ""
