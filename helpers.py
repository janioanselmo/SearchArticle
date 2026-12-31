"""Pure helpers used by the SearchArticle UI.

This module has zero side-effects and zero network dependencies, so it can
be unit-tested without spinning up a Tk root or hitting external APIs.

Anything that talks to the network lives in ``http_client.py``; anything
that builds the GUI lives in ``searchArticle.py``.
"""

from __future__ import annotations

import html
import re
import unicodedata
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


# Tags the sources leave in titles. Only pairs are removed: "a<b" and "p < 0.05" are text.
_TAG_PAIR = re.compile(
    r"<((?:jats|mml):[\w-]+|math|i|b|em|strong|u|sub|sup|sc|scp|span)(?:\s[^<>]*)?>(.*?)</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)


def clean_title(title) -> str:
    """Title as plain text: entities decoded, formatting tags and line breaks removed."""
    text = html.unescape(str(title or ""))
    previous = None
    while text != previous:
        previous, text = text, _TAG_PAIR.sub(r"\2", text)
    return " ".join(text.split())


def fold(text: str) -> str:
    """Lower case, without accents, commas or periods, to compare names."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c) and c not in ",.")


# =========================
# QUERIES
# =========================
# Words the arXiv index leaves out: requiring any of them returns nothing.
ARXIV_IGNORED = frozenset(
    "a an and are as at be but by for if in into is it no not of on or such that the their then there these "
    "they this to was will with".split()
)


def author_words(author: str) -> list[str]:
    """Words of a typed author name, without the symbols that have a meaning in a query."""
    return re.findall(r"\w+(?:[-'’]\w+)*", author)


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


# Inline math as arXiv sends it. "$5 to $10" is money: a space comes before the second "$".
_MATH = re.compile(r"((?<!\\)\$(?=\S)[^$]*?(?<=[^\s\\])\$(?!\d))")


def latex_escape(text: str) -> str:
    """Escape the characters that break LaTeX, keeping the math and the escapes already there."""
    parts = _MATH.split(text)
    for i, part in enumerate(parts):
        if i % 2:  # Inside math, "_", "^" and "$" have their own meaning
            parts[i] = re.sub(r"(?<!\\)([%&#])", r"\\\1", part)
        else:
            part = re.sub(r"(?<!\\)([%&#_$])", r"\\\1", part)
            parts[i] = re.sub(r"(?<!\\)\^", r"\\^{}", part)
    return "".join(parts)


def author_matches(article: dict, wanted: str) -> bool:
    """Author filter that ignores case and accents and accepts both name orders."""
    names = "\n".join([article.get("author", ""), *(article.get("authors") or [])])
    return fold(wanted) in fold(names)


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
def _is_preprint(article: dict) -> bool:
    return article.get("source") == "arXiv" or clean_doi(article.get("doi")).lower().startswith("10.48550/")


def _family_names(article: dict) -> set[str]:
    """Family names; a name in one piece ("Ana Silva", "Silva A") gives all its long words."""
    names = set()
    for name in article.get("authors") or []:
        family, comma, _given = name.partition(",")
        names.update([fold(family)] if comma else [w for w in fold(name).split() if len(w) > 2])
    return names


def same_work(a: dict, b: dict) -> bool:
    """True when two records with the same title are surely the same article.

    Two published DOIs are always different works. Otherwise the year must match (a
    preprint may come out one year apart) and so must an author.
    """
    if not clean_doi(a.get("doi")) and not clean_doi(b.get("doi")):
        return True
    preprint = _is_preprint(a) or _is_preprint(b)
    if clean_doi(a.get("doi")) and clean_doi(b.get("doi")) and not preprint:
        return False
    years = safe_year(a.get("year")), safe_year(b.get("year"))
    if None in years or abs(years[0] - years[1]) > (1 if preprint else 0):
        return False
    return bool(_family_names(a) & _family_names(b))


def _merge(kept: dict, other: dict) -> dict:
    """The published record of the two, with the open PDF of the other when it has none."""

    def published(article):
        return bool(clean_doi(article.get("doi"))) and not _is_preprint(article)

    if published(other) and not published(kept):
        kept, other = other, kept
    has_open = kept.get("pdf_url") and not kept.get("publisher_pdf")
    if not has_open and other.get("pdf_url") and not other.get("publisher_pdf"):
        kept = {**kept, "pdf_url": other["pdf_url"], "publisher_pdf": False}
    return kept


def dedupe_results(data: list[dict]) -> list[dict]:
    """Join records with the same DOI, or with the same title when it is surely the same work."""
    by_doi: dict[str, int] = {}
    by_title: dict[str, list[int]] = {}
    unique: list[dict] = []
    for article in data:
        doi = clean_doi(article.get("doi")).lower()
        title = re.sub(r"\W+", "", article.get("title", "").lower())
        if not doi and not title:
            continue
        index = by_doi.get(doi) if doi else None
        if index is None and title:
            index = next((i for i in by_title.get(title, []) if same_work(unique[i], article)), None)
        if index is None:
            index = len(unique)
            unique.append(article)
        else:
            unique[index] = _merge(unique[index], article)
        if doi:
            by_doi[doi] = index
        if title and index not in by_title.setdefault(title, []):
            by_title[title].append(index)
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
        "title": clean_title(title),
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

    Different APIs name the type field differently, and DOAJ has the format in
    ``content_type`` beside a ``type`` that says "fulltext", so we check them all.
    """
    for link in links or []:
        url = link.get("url") or ""
        kinds = " ".join(
            str(link.get(field) or "") for field in ("documentStyle", "type", "contentType", "content_type")
        ).lower()
        if url and ("pdf" in kinds or url.lower().endswith(".pdf")):
            return url
    return ""


def identifier_value(identifiers: list, identifier_type: str) -> str:
    """Return the identifier whose ``type`` matches (case-insensitive)."""
    for identifier in identifiers or []:
        if (identifier.get("type") or "").lower() == identifier_type:
            return identifier.get("id") or ""
    return ""
