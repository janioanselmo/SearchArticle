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

    Strips the ``doi.org`` address (http or https, with or without ``dx.``), takes the first whitespace-separated
    token, and returns an empty string for falsy input.
    """
    value = str(doi or "").strip()
    if not value:
        return ""
    parts = value.split()
    if not parts:
        return ""
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", parts[0], flags=re.IGNORECASE)


def safe_year(value) -> Optional[int]:
    """Convert a year-like value to ``int`` when possible."""
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


# =========================
# QUERIES
# =========================
# Words the arXiv index leaves out: requiring any of them returns nothing.
ARXIV_IGNORED = frozenset(
    "a an and are as at be but by for if in into is it no not of on or such that the their then there these "
    "they this to was will with".split()
)


def arxiv_query(query: str) -> str:
    """Require every word in arXiv, which joins loose words with OR.

    Quoted phrases stay whole. A query with AND, OR, NOT or ANDNOT in capitals goes as typed.
    """
    query = re.sub("[\u201c\u201d]", '"', query)
    outside_quotes = re.sub(r'"[^"]*"', " ", query)
    if re.search(r"\b(AND|OR|NOT|ANDNOT)\b", outside_quotes):
        return f"all:{query}"
    terms = re.findall(r'"[^"]*\w[^"]*"|\w+(?:[-\'’.]\w+)*', query)
    required = [term for term in terms if term.lower() not in ARXIV_IGNORED] or terms
    return " AND ".join(f"all:{term}" for term in required) or f"all:{query}"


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


def year_range_error(year_from, year_to) -> bool:
    """True when a filled year field is not a 4-digit year or the range is inverted."""
    years = []
    for value in (year_from, year_to):
        if not value:
            continue
        if not re.fullmatch(r"[0-9]{4}", str(value)):
            return True
        years.append(int(value))
    return len(years) == 2 and years[0] > years[1]


def person_name(family="", given="", name="") -> str:
    """BibTeX name: ``Family, Given`` when split, else the display name as it came."""
    family, given = str(family or "").strip(), str(given or "").strip()
    if family and given:
        return f"{family}, {given}"
    return family or given or str(name or "").strip()


def display_name(name: str) -> str:
    """``Family, Given`` -> ``Given Family`` for the table and the CSV."""
    family, comma, given = name.partition(",")
    return f"{given.strip()} {family.strip()}" if comma else name


def bibtex_authors(article: dict) -> str:
    """Join authors with `` and ``, the only separator BibTeX understands."""
    names = article.get("authors")
    if names is None:
        return article.get("author", "")
    # A name holding " and " (an institution) must be braced to stay a single author.
    return " and ".join(f"{{{n}}}" if re.search(r"\sand\s", n, re.I) else n for n in names)


def author_matches(article: dict, wanted: str) -> bool:
    """Case-insensitive author filter, accepting both name orders."""
    names = [n.replace(",", "") for n in article.get("authors") or []]
    return wanted in "\n".join([article.get("author", ""), *names]).lower()


def generate_bib_key(entry: dict) -> str:
    """BibTeX key from author last name, year and first title word."""
    if entry.get("authors"):
        family, comma, _given = entry["authors"][0].partition(",")
        last_author = family if comma else (family.split() or ["Author"])[-1]
    else:
        author_words = (entry.get("author") or "").split(",")[0].split()
        last_author = author_words[-1] if author_words else "Author"
    year = entry.get("year") or ""
    title_field = entry.get("title") or ""
    first_word = title_field.split()[0] if title_field.split() else "Untitled"
    return re.sub(r"\W+", "", f"{last_author}{year}{first_word}")


def unique_bib_keys(entries: list[dict]) -> list[str]:
    """One key per entry; repeated keys get a, b, c... after the first one."""
    used: set[str] = set()
    keys = []
    for entry in entries:
        base = key = generate_bib_key(entry)
        n = 0
        while key.lower() in used:
            n += 1
            key = f"{base}{chr(96 + n)}" if n <= 26 else f"{base}{n}"
        used.add(key.lower())
        keys.append(key)
    return keys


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
    authors: Optional[list] = None,
    publisher_pdf: bool = False,
) -> dict:
    """Normalize a search result into the shape used across the app.

    ``authors`` is the list used by BibTeX (see :func:`person_name`); ``author`` is
    only the display text. ``publisher_pdf`` marks a PDF link that may be paywalled.
    """
    if authors is not None:
        authors = [name for name in authors if name]
        author = ", ".join(display_name(name) for name in authors)
    return {
        "title": title or "",
        "author": author or "",
        "authors": authors,
        "publisher_pdf": publisher_pdf,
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
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0] is not None:
            return parts[0][0]
    return ""


def crossref_pdf_url(item: dict) -> str:
    """First entry in Crossref's ``link`` array that looks like a PDF."""
    for link in item.get("link", []) or []:
        content_type = (link.get("content-type") or "").lower()
        url = link.get("URL") or ""
        if "pdf" in content_type or url.lower().endswith(".pdf"):
            return url
    return ""


def first_pdf_link(links: list) -> str:
    """First PDF-looking URL in a list of heterogeneous link records.

    Different APIs name the type field differently (``documentStyle``,
    ``type``, ``contentType``), so we check them all.
    """
    for link in links or []:
        url = link.get("url") or ""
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
        if (identifier.get("type") or "").lower() == identifier_type:
            return identifier.get("id") or ""
    return ""
