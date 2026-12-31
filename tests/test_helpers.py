"""Smoke tests for the pure helpers used by SearchArticle.

These tests lock down the data-massaging functions that the GUI depends on.
They do NOT touch the network: every input is a literal Python value.
"""

import pytest

from helpers import (
    arxiv_query,
    build_article,
    clean_doi,
    crossref_pdf_url,
    crossref_year,
    dedupe_results,
    first,
    first_pdf_link,
    generate_bib_key,
    identifier_value,
    latex_escape,
    safe_pdf_filename,
    safe_year,
    year_matches,
)


# ----------------------------------------------------------------------
# clean_doi
# ----------------------------------------------------------------------
class TestCleanDoi:
    def test_strips_https_prefix(self):
        assert clean_doi("https://doi.org/10.1000/xyz") == "10.1000/xyz"

    def test_strips_old_addresses(self):
        for prefix in ("http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "HTTPS://DOI.ORG/"):
            assert clean_doi(prefix + "10.1000/xyz") == "10.1000/xyz"

    def test_keeps_bare_doi(self):
        assert clean_doi("10.1000/xyz") == "10.1000/xyz"

    def test_first_whitespace_token(self):
        assert clean_doi("10.1000/xyz extra ignored") == "10.1000/xyz"

    def test_handles_none(self):
        assert clean_doi(None) == ""

    def test_handles_empty(self):
        assert clean_doi("") == ""
        assert clean_doi("   ") == ""


# ----------------------------------------------------------------------
# safe_year / year_matches
# ----------------------------------------------------------------------
class TestSafeYear:
    def test_int(self):
        assert safe_year(2024) == 2024

    def test_string(self):
        assert safe_year("2024") == 2024

    def test_garbage(self):
        assert safe_year("abc") is None

    def test_none(self):
        assert safe_year(None) is None

    def test_empty(self):
        assert safe_year("") is None


class TestYearMatches:
    def test_within_range(self):
        assert year_matches(2022, 2020, 2024) is True

    def test_at_lower_bound(self):
        assert year_matches(2020, 2020, 2024) is True

    def test_at_upper_bound(self):
        assert year_matches(2024, 2020, 2024) is True

    def test_below_range(self):
        assert year_matches(2019, 2020, 2024) is False

    def test_above_range(self):
        assert year_matches(2025, 2020, 2024) is False

    def test_no_bounds_accepts_anything(self):
        assert year_matches(2024, None, None) is True

    def test_invalid_year_is_accepted(self):
        # Unparsable year should NOT be silently filtered out — the upstream
        # caller may still want to keep the record visible for review.
        assert year_matches("not-a-year", 2020, 2024) is True


# ----------------------------------------------------------------------
# first
# ----------------------------------------------------------------------
class TestFirst:
    def test_list_with_value(self):
        assert first(["a", "b"]) == "a"

    def test_empty_list_uses_default(self):
        assert first([], default="x") == "x"

    def test_string_passes_through(self):
        assert first("only") == "only"

    def test_none_uses_default(self):
        assert first(None, default="d") == "d"


# ----------------------------------------------------------------------
# generate_bib_key
# ----------------------------------------------------------------------
class TestGenerateBibKey:
    def test_normal_entry(self):
        entry = {"author": "Anselmo, Janio", "year": 2024, "title": "Biofeedback HRV"}
        assert generate_bib_key(entry) == "Anselmo2024Biofeedback"

    def test_first_author_only(self):
        entry = {
            "author": "Anselmo, Janio, Doe, John",
            "year": 2023,
            "title": "Multi author paper",
        }
        assert generate_bib_key(entry) == "Anselmo2023Multi"

    def test_empty_fields_fallback(self):
        # Generator must not crash even when fields are missing.
        key = generate_bib_key({"author": "", "year": "", "title": ""})
        # Author -> Author, Year -> empty, Title -> Untitled.
        assert key == "AuthorUntitled"


# ----------------------------------------------------------------------
# latex_escape
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "text, expected",
    [
        ("50% of A&B, x_1 #2", r"50\% of A\&B, x\_1 \#2"),
        ("Costs from $5 to $10", r"Costs from \$5 to \$10"),
        ("10^5 cells", r"10\^{}5 cells"),
        (r"The $\alpha_s^2$ and $\Lambda$ at 5%", r"The $\alpha_s^2$ and $\Lambda$ at 5\%"),
        (r"Already 50\% and A\&B", r"Already 50\% and A\&B"),
        ("Café – naïve", "Café – naïve"),
    ],
)
def test_latex_escape(text, expected):
    assert latex_escape(text) == expected


# ----------------------------------------------------------------------
# safe_pdf_filename
# ----------------------------------------------------------------------
class TestSafePdfFilename:
    def test_basic_title(self):
        assert safe_pdf_filename({"title": "Hello World"}) == "Hello_World.pdf"

    def test_strips_unsafe_chars(self):
        assert safe_pdf_filename({"title": "A/B\\C:D"}) == "ABCD.pdf"

    def test_empty_title_fallback(self):
        assert safe_pdf_filename({"title": ""}) == "article.pdf"

    def test_long_title_capped(self):
        # Filename body capped at 90 chars + ".pdf".
        long_title = "x" * 200
        result = safe_pdf_filename({"title": long_title})
        assert result.endswith(".pdf")
        assert len(result) <= 90 + 4


# ----------------------------------------------------------------------
# dedupe_results
# ----------------------------------------------------------------------
class TestDedupeResults:
    def test_dedupe_by_doi(self):
        items = [
            {"doi": "10.1/aaa", "title": "X"},
            {"doi": "https://doi.org/10.1/aaa", "title": "Y"},  # same DOI normalized
            {"doi": "10.1/bbb", "title": "Z"},
        ]
        out = dedupe_results(items)
        assert [item["doi"] for item in out] == ["10.1/aaa", "10.1/bbb"]

    def test_dedupe_by_title_when_no_doi(self):
        items = [
            {"doi": "", "title": "Same Title"},
            {"doi": "", "title": "Same Title!"},   # normalizes equal
            {"doi": "", "title": "Different"},
        ]
        out = dedupe_results(items)
        assert len(out) == 2

    def test_same_work_with_and_without_doi(self):
        base = {"title": "Yeast poration", "year": 2020}
        doi = {**base, "doi": "10.1/a", "authors": ["Silva, Ana"], "source": "Crossref", "pdf_url": ""}
        bare = {**base, "doi": "", "authors": ["Ana Silva"], "source": "CORE", "pdf_url": "http://oa/x.pdf"}
        for items in ([doi, bare], [bare, doi]):
            (only,) = dedupe_results(items)
            assert (only["doi"], only["pdf_url"]) == ("10.1/a", "http://oa/x.pdf")

    def test_preprint_joins_the_published_version(self):
        paper = {"title": "Hysteresis", "year": 2026, "doi": "10.1/a", "authors": ["Silva, Ana"], "source": "OpenAlex"}
        arxiv = {**paper, "year": "2025", "doi": "", "authors": ["Ana Silva"], "source": "arXiv", "pdf_url": "http://a/x.pdf"}
        (only,) = dedupe_results([arxiv, paper])
        assert (only["doi"], only["year"], only["pdf_url"]) == ("10.1/a", 2026, "http://a/x.pdf")

    @pytest.mark.parametrize(
        "change",
        [
            {"doi": "10.1/b"},
            {"doi": "", "year": 2021},
            {"doi": "", "authors": ["Costa, Bia"]},
            {"doi": "", "authors": []},
        ],
    )
    def test_doubtful_same_title_is_kept(self, change):
        editorial = {"title": "Editorial", "year": 2020, "doi": "10.1/a", "authors": ["Silva, Ana"]}
        assert len(dedupe_results([editorial, {**editorial, **change}])) == 2

    def test_open_pdf_of_the_dropped_record_is_kept(self):
        closed = {"doi": "10.1/a", "title": "T", "pdf_url": "http://publisher/x.pdf", "publisher_pdf": True}
        opened = {"doi": "10.1/A", "title": "T", "pdf_url": "http://oa/x.pdf", "publisher_pdf": False}
        assert dedupe_results([closed, opened])[0]["pdf_url"] == "http://oa/x.pdf"
        assert dedupe_results([opened, closed])[0]["pdf_url"] == "http://oa/x.pdf"
        # A publisher link may be paywalled: it is not lent to the other record.
        assert dedupe_results([{"doi": "10.1/a", "title": "T"}, closed])[0].get("pdf_url") is None


# ----------------------------------------------------------------------
# titles
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw, shown",
    [
        ("In <i>S. cerevisiae</i>", "In S. cerevisiae"),
        ("LiFePO&lt;sub&gt;4&lt;/sub&gt; &amp; more", "LiFePO4 & more"),
        ('<jats:italic>E. coli</jats:italic> <span class="x">b\n c</span>', "E. coli b c"),
        ("p < 0.05", "p < 0.05"),
        ("p &lt; 0.05 and q &gt; 1", "p < 0.05 and q > 1"),
        ("When a<b and c>d", "When a<b and c>d"),
        ("Order x <i> y", "Order x <i> y"),
        (None, ""),
    ],
)
def test_title_loses_tags_but_not_text(raw, shown):
    assert build_article(title=raw)["title"] == shown


# ----------------------------------------------------------------------
# build_article
# ----------------------------------------------------------------------
class TestBuildArticle:
    def test_normalizes_doi(self):
        article = build_article(
            title="T",
            author="A",
            doi="https://doi.org/10.1/abc",
            year=2024,
            url="http://x",
            source="Test",
        )
        assert article["doi"] == "10.1/abc"
        assert article["source"] == "Test"
        assert article["pdf_url"] == ""

    def test_keeps_pdf_url_when_provided(self):
        article = build_article(source="Test", pdf_url="http://pdf")
        assert article["pdf_url"] == "http://pdf"


# ----------------------------------------------------------------------
# crossref_year
# ----------------------------------------------------------------------
class TestCrossrefYear:
    def test_published_print(self):
        item = {"published-print": {"date-parts": [[2024, 3, 15]]}}
        assert crossref_year(item) == 2024

    def test_falls_back_to_online(self):
        item = {"published-online": {"date-parts": [[2023]]}}
        assert crossref_year(item) == 2023

    def test_empty_returns_empty_string(self):
        assert crossref_year({}) == ""

    def test_malformed_returns_empty_string(self):
        assert crossref_year({"published-print": {"date-parts": [[]]}}) == ""


# ----------------------------------------------------------------------
# crossref_pdf_url
# ----------------------------------------------------------------------
class TestCrossrefPdfUrl:
    def test_pdf_content_type(self):
        item = {"link": [{"URL": "http://x/y", "content-type": "application/pdf"}]}
        assert crossref_pdf_url(item) == "http://x/y"

    def test_pdf_extension_fallback(self):
        item = {"link": [{"URL": "http://x/y.pdf", "content-type": "text/html"}]}
        assert crossref_pdf_url(item) == "http://x/y.pdf"

    def test_no_pdf_link(self):
        item = {"link": [{"URL": "http://x", "content-type": "text/html"}]}
        assert crossref_pdf_url(item) == ""


# ----------------------------------------------------------------------
# first_pdf_link / identifier_value
# ----------------------------------------------------------------------
class TestFirstPdfLink:
    def test_documentStyle_pdf(self):
        links = [{"url": "http://a.pdf", "documentStyle": "pdf"}]
        assert first_pdf_link(links) == "http://a.pdf"

    def test_type_pdf(self):
        links = [{"url": "http://a", "type": "pdf"}]
        assert first_pdf_link(links) == "http://a"

    def test_contentType_pdf(self):
        links = [{"url": "http://a", "contentType": "application/pdf"}]
        assert first_pdf_link(links) == "http://a"

    def test_extension_pdf(self):
        links = [{"url": "http://a/x.pdf"}]
        assert first_pdf_link(links) == "http://a/x.pdf"

    def test_none(self):
        assert first_pdf_link(None) == ""
        assert first_pdf_link([]) == ""


class TestIdentifierValue:
    def test_matches_by_type(self):
        identifiers = [{"type": "doi", "id": "10.1/abc"}, {"type": "issn", "id": "1234"}]
        assert identifier_value(identifiers, "doi") == "10.1/abc"

    def test_case_insensitive(self):
        identifiers = [{"type": "DOI", "id": "10.1/abc"}]
        assert identifier_value(identifiers, "doi") == "10.1/abc"

    def test_missing_returns_empty(self):
        assert identifier_value([{"type": "issn", "id": "1234"}], "doi") == ""

    def test_none_input(self):
        assert identifier_value(None, "doi") == ""


# --- arXiv query -----------------------------------------------------------
@pytest.mark.parametrize(
    ("typed", "sent"),
    [
        ("magnetic hysteresis", "all:magnetic AND all:hysteresis"),
        ("Theory of hysteresis on the lattice", "all:Theory AND all:hysteresis AND all:lattice"),
        ('"theory of everything" string', 'all:"theory of everything" AND all:string'),
        ("“domain wall” noise", 'all:"domain wall" AND all:noise'),
        ("self-assembly, Barkhausen's Fe(III)", "all:self-assembly AND all:Barkhausen's AND all:Fe AND all:III"),
        ("histerese magnética", "all:histerese AND all:magnética"),
        ('"" hysteresis', "all:hysteresis"),
        ("on the", "all:on AND all:the"),
        ("magnetic OR ferrite", "all:magnetic OR ferrite"),
        ('"AND gate" magnetic', 'all:"AND gate" AND all:magnetic'),
    ],
)
def test_arxiv_query_requires_every_word(typed, sent):
    assert arxiv_query(typed) == sent


def test_doaj_pdf_link_is_recognized():
    links = [
        {"content_type": "text/html", "type": "fulltext", "url": "http://x/1"},
        {"content_type": "pdf", "type": "fulltext", "url": "http://x/2"},
    ]
    assert first_pdf_link(links) == "http://x/2"
