"""Search, export and download with simulated answers. No network access."""

from __future__ import annotations

import csv
import logging
import logging.handlers
import socket
import threading
import time
import tkinter as tk

import bibtexparser
import pytest
import requests

# Importing the app opens the log file beside the script; keep the tests out of it.
_file_handler = logging.handlers.RotatingFileHandler
logging.handlers.RotatingFileHandler = lambda *a, **k: logging.NullHandler()
import searchArticle as sa  # noqa: E402
from http_client import APP_VERSION, build_user_agent  # noqa: E402

logging.handlers.RotatingFileHandler = _file_handler


class FakeResponse:
    def __init__(self, status=200, data=None, content=b"", headers=None, chunks=None):
        self.status_code = status
        self._data = data
        self.content = content
        self.headers = headers or {}
        self._chunks = chunks

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)

    def iter_content(self, chunk_size=1):
        for chunk in self._chunks or [self.content]:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk


class FakeSession:
    """Answers by URL fragment; a list is consumed one answer per call."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((url, kwargs))
        for fragment, answer in self.routes.items():
            if fragment in url:
                if isinstance(answer, list):
                    answer = answer.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return FakeResponse(404)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("network access in a test")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setattr(sa, "APP_EMAIL", "reader@example.org")
    boxes = []
    for kind in ("showwarning", "showinfo", "showerror"):
        monkeypatch.setattr(sa.messagebox, kind, lambda *a, k=kind: boxes.append((k, a[1])))
    return boxes


@pytest.fixture(scope="module")
def root():
    try:
        window = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    window.withdraw()
    yield window
    window.destroy()


@pytest.fixture
def app(root):
    return sa.ArticleSearcherApp(root)


def search(app, sources, year_from=None, year_to=None, author=""):
    """Run the worker in this thread and deliver its `after` callback."""
    pending = []
    app.root.after, original = (lambda ms, f, *a: pending.append((f, a))), app.root.after
    try:
        app._search_worker("q", year_from, year_to, author, sources)
    finally:
        app.root.after = original
    for function, args in pending:
        function(*args)


def openalex(**fields):
    work = {
        "display_name": "Good",
        "authorships": [{"author": {"display_name": "Ana Silva"}}],
        "doi": "https://doi.org/10.1/good",
        "publication_year": 2020,
        "primary_location": {"landing_page_url": "http://x"},
        "best_oa_location": {"pdf_url": "http://x/a.pdf"},
    }
    return {**work, **fields}


# --- failures are visible -------------------------------------------------
def test_failed_sources_are_shown(app):
    app.session = FakeSession(
        {
            "openalex": FakeResponse(data={"results": [openalex()]}),
            "semanticscholar": FakeResponse(429),
            "arxiv": requests.ConnectionError("down"),
        }
    )
    search(app, ["openalex", "semantic", "arxiv"])
    status = app.status_var.get()
    assert status.startswith("1 resultado(s)")
    assert "Semantic Scholar (limite de uso)" in status
    assert "arXiv (erro de rede ou de resposta)" in status
    assert "OpenAlex" not in status


def test_no_results_is_not_a_failure(app):
    app.session = FakeSession({"openalex": FakeResponse(data={"results": []})})
    search(app, ["openalex"])
    assert app.status_var.get() == "0 resultado(s)"


def test_retry_after_rate_limit(app):
    paper = {"title": "T", "authors": [], "year": 2020, "externalIds": None, "openAccessPdf": None}
    app.session = FakeSession(
        {"semanticscholar": [FakeResponse(429), FakeResponse(data={"data": [paper]})]}
    )
    search(app, ["semantic"])
    assert app.status_var.get() == "1 resultado(s)"


def test_crossref_rate_limit_reason(app):
    app.session = FakeSession({"crossref": FakeResponse(429)})
    search(app, ["crossref"])
    assert "Crossref (limite de uso)" in app.status_var.get()


@pytest.mark.parametrize(
    "source, answers",
    [
        ("crossref", {"crossref": [FakeResponse(429), FakeResponse(data={"message": {"items": [{"title": ["T"]}]}})]}),
        ("pubmed", "pubmed"),
    ],
)
def test_crossref_and_pubmed_retry_after_rate_limit(app, source, answers):
    if answers == "pubmed":
        answers = pubmed(PUBMED_ARTICLE)
        answers = {name: [FakeResponse(429), answer] for name, answer in answers.items()}
    app.session = FakeSession(answers)
    search(app, [source])
    assert app.status_var.get() == "1 resultado(s)"


def test_silent_source_does_not_hold_the_search(app, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(sa, "SOURCE_LIMIT_S", 0.3)
    monkeypatch.setattr(app, "search_pubmed", lambda *a: release.wait(20) and [])
    app.session = FakeSession({"openalex": FakeResponse(data={"results": [openalex()]})})
    start = time.monotonic()
    search(app, ["openalex", "pubmed"])
    elapsed = time.monotonic() - start
    # What is left behind must not keep the app from closing.
    left_behind = [t for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon]
    release.set()
    assert elapsed < 5 and not left_behind
    assert app.status_var.get() == "1 resultado(s) | BUSCA INCOMPLETA, sem resposta de: PubMed (tempo esgotado)"


def test_every_request_has_a_timeout(app):
    app.session = FakeSession({**pubmed(PUBMED_ARTICLE), "crossref": FakeResponse(data={})})
    app.search_pubmed("a")
    app.search_crossref("a")
    assert len(app.session.calls) == 3
    assert all(kwargs["timeout"] for _, kwargs in app.session.calls)


def test_pubmed_refusal_is_a_failure(app):
    app.session = FakeSession({"esearch": FakeResponse(data={"esearchresult": {"ERROR": "x"}})})
    search(app, ["pubmed"])
    assert "PubMed (erro" in app.status_var.get()


def test_network_page_is_not_an_empty_arxiv_answer(app):
    app.session = FakeSession({"arxiv": FakeResponse(content=b"<html><body>login</body></html>")})
    search(app, ["arxiv"])
    assert "arXiv (erro de rede ou de resposta)" in app.status_var.get()


def test_core_works_without_key(app, monkeypatch):
    monkeypatch.setattr(sa, "CORE_API_KEY", "")
    app.session = FakeSession({"core": FakeResponse(data={"results": [{"title": "T"}]})})
    search(app, ["core"])
    assert app.status_var.get() == "1 resultado(s)"
    assert "Authorization" not in app.session.calls[0][1]["headers"]


def test_core_sends_the_key_when_there_is_one(app, monkeypatch):
    monkeypatch.setattr(sa, "CORE_API_KEY", "x")
    app.session = FakeSession({"core": FakeResponse(data={"results": []})})
    search(app, ["core"])
    assert app.session.calls[0][1]["headers"]["Authorization"] == "Bearer x"


@pytest.mark.parametrize("key, shown", [("", True), ("x", False)])
def test_core_rate_limit_mentions_the_key(app, monkeypatch, key, shown):
    monkeypatch.setattr(sa, "CORE_API_KEY", key)
    app.session = FakeSession({"core": FakeResponse(429)})
    search(app, ["core"])
    assert "CORE (limite de uso" in app.status_var.get()
    assert ("CORE_API_KEY" in app.status_var.get()) == shown


# --- null fields ----------------------------------------------------------
def test_null_fields_do_not_drop_the_source(app):
    broken = openalex(
        display_name="Nulls", doi=None, primary_location=None, best_oa_location=None,
        authorships=[{"author": None}],
    )
    app.session = FakeSession({"openalex": FakeResponse(data={"results": [broken, openalex()]})})
    search(app, ["openalex"])
    assert [r["title"] for r in app.results] == ["Nulls", "Good"]


def test_unreadable_record_is_counted(app):
    app.session = FakeSession({"openalex": FakeResponse(data={"results": ["?", openalex()]})})
    search(app, ["openalex"])
    assert app.status_var.get() == "1 resultado(s) | 1 registro(s) ilegível(is) ignorado(s)"


@pytest.mark.parametrize(
    "source, fragment, data",
    [
        ("semantic", "semanticscholar", {"data": [{"title": "T", "authors": None, "externalIds": None}]}),
        ("europepmc", "ebi.ac.uk", {"resultList": {"result": [{"title": "T", "fullTextUrlList": None, "pmcid": None}]}}),
        ("core", "core.ac.uk", {"results": [{"title": "T", "authors": [{"name": "Silva, Ana"}], "repositoryDocument": None}]}),
        ("doaj", "doaj.org", {"results": [{"bibjson": {"title": "T", "link": None, "author": None, "identifier": [{"type": None}]}}]}),
    ],
)
def test_null_fields_per_source(app, monkeypatch, source, fragment, data):
    monkeypatch.setattr(sa, "CORE_API_KEY", "x")
    app.session = FakeSession({fragment: FakeResponse(data=data)})
    search(app, [source])
    assert [r["title"] for r in app.results] == ["T"]
    assert app.status_var.get() == "1 resultado(s)"


# --- year range -----------------------------------------------------------
def sent(app):
    url, kwargs = app.session.calls[0]
    return url, kwargs.get("params") or kwargs.get("json")


def test_year_range_is_sent_to_each_api(app, monkeypatch):
    monkeypatch.setattr(sa, "CORE_API_KEY", "x")
    feed = b'<feed xmlns="http://www.w3.org/2005/Atom"/>'

    app.session = FakeSession({"semantic": FakeResponse(data={})})
    app.search_semantic("a", "2019", "2021")
    assert sent(app)[1]["year"] == "2019-2021"

    app.session = FakeSession({"arxiv": FakeResponse(content=feed)})
    app.search_arxiv("a", "2019", None)
    assert sent(app)[1]["search_query"] == "(all:a) AND submittedDate:[201901010000 TO 299912312359]"

    app.session = FakeSession({"arxiv": FakeResponse(content=feed)})
    app.search_arxiv("theory of hysteresis", "2019", "2021")
    dates = "submittedDate:[201901010000 TO 202112312359]"
    assert sent(app)[1]["search_query"] == f"(all:theory AND all:hysteresis) AND {dates}"

    app.session = FakeSession({"doaj": FakeResponse(data={})})
    app.search_doaj("a", None, "2021")
    assert sa.quote("(a) AND bibjson.year:[1800 TO 2021]") in sent(app)[0]

    app.session = FakeSession({"ebi": FakeResponse(data={})})
    app.search_europepmc("a OR b", "2019", "2021")
    assert sent(app)[1]["query"] == "(a OR b) AND PUB_YEAR:[2019 TO 2021]"

    records = [{"title": str(n), "yearPublished": 2000 + n % 25} for n in range(100)]
    app.session = FakeSession({"core": FakeResponse(data={"results": records})})
    found = app.search_core("a", "2020", "2024")
    assert sent(app)[1]["limit"] == 100
    assert len(found) == 20


def test_queries_without_year_are_unchanged(app):
    app.session = FakeSession({"ebi": FakeResponse(data={})})
    app.search_europepmc("a OR b")
    assert sent(app)[1]["query"] == "a OR b"


PUBMED_ARTICLE = """<PubmedArticle><MedlineCitation><PMID>123</PMID><Article>
<Journal><JournalIssue><PubDate><Year>2020</Year></PubDate></JournalIssue></Journal>
<ArticleTitle>Vaccine in <i>Pichia</i> with H<sub>2</sub>O</ArticleTitle>
<AuthorList><Author><LastName>Silva</LastName><ForeName>Ana</ForeName></Author>
<Author><CollectiveName>INDIGO consortium</CollectiveName></Author><Author/></AuthorList>
</Article></MedlineCitation><PubmedData>
<ReferenceList><Reference><ArticleIdList><ArticleId IdType="doi">10.1/cited</ArticleId></ArticleIdList></Reference></ReferenceList>
</PubmedData></PubmedArticle>"""


def pubmed(*articles):
    return {
        "esearch": FakeResponse(data={"esearchresult": {"idlist": ["123"] * len(articles)}}),
        "efetch": FakeResponse(content=f"<PubmedArticleSet>{''.join(articles)}</PubmedArticleSet>".encode()),
    }


def test_pubmed_range_and_journal_year(app):
    app.session = FakeSession(pubmed(PUBMED_ARTICLE))
    article = app.search_pubmed("a", "2020", "2021")[0]
    assert sent(app)[1]["term"] == '(a) AND ("2020/01/01"[Date - Publication] : "2021/12/31"[Date - Publication])'
    assert (article["year"], article["url"]) == (2020, "https://pubmed.ncbi.nlm.nih.gov/123/")
    # Online in the range, but the issue is from another year
    assert app.search_pubmed("a", "2018", "2019") == []


def test_pubmed_title_and_group_author_are_whole(app):
    app.session = FakeSession(pubmed(PUBMED_ARTICLE))
    article = app.search_pubmed("a")[0]
    assert article["title"] == "Vaccine in Pichia with H2O"
    assert article["authors"] == ["Silva, Ana", "INDIGO consortium"]
    assert article["doi"] == ""  # the only DOI there is from a reference


def test_pubmed_book(app):
    book = """<PubmedBookArticle><BookDocument><PMID>9</PMID><ArticleIdList><ArticleId IdType="doi">10.1/b</ArticleId></ArticleIdList>
    <Book><BookTitle>The <i>Book</i></BookTitle><PubDate><Year>2019</Year></PubDate></Book></BookDocument></PubmedBookArticle>"""
    app.session = FakeSession(pubmed(book))
    article = app.search_pubmed("a")[0]
    assert (article["title"], article["year"], article["doi"]) == ("The Book", 2019, "10.1/b")


@pytest.mark.parametrize("year_from, year_to", [("abc", ""), ("20", ""), ("2022", "2020")])
def test_invalid_year_is_refused_before_searching(app, isolated, year_from, year_to):
    app.entry_keyword.insert(0, "q")
    app.entry_year_from.insert(0, year_from)
    app.entry_year_to.insert(0, year_to)
    app.run_search()
    assert not app._busy
    assert isolated[0][0] == "showwarning" and "Ano inválido" in isolated[0][1]


# --- open access ----------------------------------------------------------
def test_unpaywall_is_asked_for_crossref_links(app):
    def item(doi):
        return {
            "title": ["T " + doi],
            "DOI": doi,
            "author": [{"family": "Silva", "given": "Ana"}, {"family": None, "name": "WHO"}],
            "published": None,
            "link": [{"URL": "http://publisher/x.pdf", "content-type": "application/pdf"}],
        }

    app.session = FakeSession(
        {
            "crossref": FakeResponse(data={"message": {"items": [item("10.1/open"), item("10.1/closed")]}}),
            "10.1/open": FakeResponse(data={"best_oa_location": {"url_for_pdf": "http://oa/x.pdf"}}),
            "10.1/closed": FakeResponse(data={"best_oa_location": None}),
        }
    )
    search(app, ["crossref"])
    assert [r["pdf_url"] for r in app.results] == ["http://oa/x.pdf", "http://publisher/x.pdf"]
    assert app.results[0]["author"] == "Ana Silva, WHO"


def test_crossref_shows_only_the_requested_years(app):
    def item(year):
        return {"title": [str(year)], "DOI": f"10.1/{year}", "published-print": {"date-parts": [[year]]}}

    app.session = FakeSession({"crossref": FakeResponse(data={"message": {"items": [item(2016), item(2017)]}})})
    assert [r["title"] for r in app.search_crossref("a", "2015", "2016")] == ["2016"]
    assert sent(app)[1]["filter"] == "from-pub-date:2015-01-01,until-pub-date:2016-12-31"
    assert len(app.search_crossref("a")) == 2


def test_without_email_nothing_personal_is_sent(app, monkeypatch):
    monkeypatch.setattr(sa, "APP_EMAIL", "")
    work = openalex(best_oa_location=None, doi="10.1/x")
    app.session = FakeSession({"openalex": FakeResponse(data={"results": [work]})})
    search(app, ["openalex"])
    assert "mailto" not in sent(app)[1]
    assert not any("unpaywall" in url for url, _ in app.session.calls)
    assert "SEARCH_ARTICLE_EMAIL" in app.status_var.get()
    assert build_user_agent("") == f"SearchArticle/{APP_VERSION}"


def test_unpaywall_address_encodes_the_doi(app):
    app.session = FakeSession({"unpaywall": FakeResponse(data={})})
    app.resolve_unpaywall_pdf("10.1002/(SICI)1097<1::AID-X#1>3.0")
    assert sent(app)[0].endswith("/v2/10.1002/%28SICI%291097%3C1%3A%3AAID-X%231%3E3.0")


@pytest.mark.parametrize(
    "fields, url",
    [
        ({"pmcid": "PMC7", "doi": "10.1/x"}, "https://europepmc.org/article/PMC/7"),
        ({"doi": "10.1/x"}, "https://doi.org/10.1/x"),
        ({}, ""),
    ],
)
def test_europepmc_link_opens(app, fields, url):
    app.session = FakeSession({"ebi": FakeResponse(data={"resultList": {"result": [{"title": "T", **fields}]}})})
    assert app.search_europepmc("a")[0]["url"] == url


# --- log ------------------------------------------------------------------
def test_log_file_has_a_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(sa, "LOG_MAX_BYTES", 200)
    _, handler = sa.log_handlers(tmp_path / "app.log")
    for n in range(100):
        handler.emit(logging.LogRecord("x", logging.INFO, "", 0, "line %d" % n, None, None))
    handler.close()
    files = list(tmp_path.iterdir())
    assert len(files) == 1 + sa.LOG_BACKUPS
    assert all(f.stat().st_size <= 200 for f in files)


def test_folder_without_permission_does_not_stop_the_app(tmp_path):
    assert len(sa.log_handlers(tmp_path / "missing" / "app.log")) == 1


# --- export ---------------------------------------------------------------
def test_bibtex_authors_and_unique_keys(app, monkeypatch, tmp_path):
    app.results = [
        sa.build_article(title="Deep model", authors=["Silva, Ana", "John Souza", "Food and Drug Administration"], year=2020),
        sa.build_article(title="Deep field", authors=["Silva, Bia"], year=2020),
    ]
    path = tmp_path / "out.bib"
    monkeypatch.setattr(sa.filedialog, "asksaveasfilename", lambda **k: str(path))
    app._fill_table()
    app.export_bibtex()
    entries = bibtexparser.loads(path.read_text(encoding="utf-8")).entries
    assert {e["ID"] for e in entries} == {"Silva2020Deep", "Silva2020Deepa"}
    first = next(e for e in entries if e["ID"] == "Silva2020Deep")
    assert first["author"] == "Silva, Ana and John Souza and {Food and Drug Administration}"


def test_bibtex_title_does_not_break_latex(app, monkeypatch, tmp_path):
    title = "50% reduction of A_B & C #1 in $H_2O$"
    app.results = [
        sa.build_article(title=title, authors=["Food & Drug Agency"], year=2020, doi="10.1/a_b", url="https://x.org/a_b?c=1&d=%20")
    ]
    path = tmp_path / "out.bib"
    monkeypatch.setattr(sa.filedialog, "asksaveasfilename", lambda **k: str(path))
    app._fill_table()
    app.export_bibtex()
    entry = bibtexparser.loads(path.read_text(encoding="utf-8")).entries[0]
    assert entry["title"] == r"50\% reduction of A\_B \& C \#1 in $H_2O$"
    assert entry["author"] == r"Food \& Drug Agency"
    assert (entry["doi"], entry["url"]) == ("10.1/a_b", "https://x.org/a_b?c=1&d=%20")
    assert app.results[0]["title"] == title


def test_csv_columns_are_unchanged(app, monkeypatch, tmp_path):
    app.results = [sa.build_article(title="T", authors=["Silva, Ana"], year=2020)]
    path = tmp_path / "out.csv"
    monkeypatch.setattr(sa.filedialog, "asksaveasfilename", lambda **k: str(path))
    app._fill_table()
    app.export_csv()
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")  # Excel needs it to show accents
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == ["title", "author", "doi", "year", "url", "source", "pdf_url"]
    assert rows[0]["author"] == "Ana Silva"


@pytest.mark.parametrize("wanted, count", [("silva", 1), ("ana silva", 1), ("silva ana", 1), ("costa", 0)])
def test_author_filter_accepts_both_orders(app, wanted, count):
    item = {"title": "T", "authorString": "x", "authorList": {"author": [{"lastName": "Silva", "firstName": "Ana"}]}}
    app.session = FakeSession({"ebi": FakeResponse(data={"resultList": {"result": [item]}})})
    search(app, ["europepmc"], author=wanted)
    assert len(app.results) == count


@pytest.mark.parametrize(
    "source, field, expected",
    [
        ("openalex", "filter", "raw_author_name.search:kotnik t"),
        ("europepmc", "query", '(q) AND AUTH:"kotnik t"'),
        ("crossref", "query.author", "kotnik t"),
        ("pubmed", "term", "(q) AND (kotnik t[Author])"),
        ("arxiv", "search_query", '(all:q) AND au:"kotnik t"'),
        ("doaj", None, sa.quote('(q) AND bibjson.author.name:("kotnik" AND "t")')),
    ],
)
def test_author_is_sent_to_the_source(app, source, field, expected):
    feed = FakeResponse(content=b'<feed xmlns="http://www.w3.org/2005/Atom"/>')
    app.session = FakeSession({"arxiv": feed, **pubmed(), "": FakeResponse(data={})})
    search(app, [source], author="kotnik, t.")
    # Asked with the author and, so that nothing shown before is lost, without it.
    values = [str((kwargs.get("params") or {}).get(field)) if field else url for url, kwargs in app.session.calls]
    assert len(values) == 2
    assert expected in values[0] and "kotnik" not in values[1]


def test_core_is_asked_for_more_when_there_is_an_author(app):
    records = [{"title": str(n), "authors": [{"name": "Kotnik, T." if n > 60 else "X"}]} for n in range(100)]
    app.session = FakeSession({"core": FakeResponse(data={"results": records})})
    search(app, ["core"], author="kotnik")
    assert sent(app)[1]["limit"] == 100
    assert len(app.results) == 39


@pytest.mark.parametrize("wanted", ["miklavcic", "miklavčič", "miklavčič, d.", "vci"])
def test_author_filter_ignores_accents(app, wanted):
    work = openalex(authorships=[{"author": {"display_name": "Miklavčič, D."}}])
    app.session = FakeSession({"openalex": FakeResponse(data={"results": [work]})})
    search(app, ["openalex"], author=wanted)
    assert len(app.results) == 1


@pytest.mark.parametrize("export", ["export_csv", "export_bibtex"])
def test_export_failure_is_shown(app, isolated, monkeypatch, tmp_path, export):
    app.results = [sa.build_article(title="T", authors=["Silva, Ana"], year=2020)]
    app._fill_table()
    monkeypatch.setattr(sa.filedialog, "asksaveasfilename", lambda **k: str(tmp_path))  # a folder
    getattr(app, export)()
    assert [kind for kind, _ in isolated] == ["showerror"]
    assert "Não foi possível gravar" in isolated[0][1]


def test_export_follows_the_order_on_screen(app, monkeypatch, tmp_path):
    app.results = [sa.build_article(title=t, authors=["Silva, Ana"], year=2020) for t in "BCA"]
    app._fill_table()
    app.sort_by("title", False)
    path = tmp_path / "out.csv"
    monkeypatch.setattr(sa.filedialog, "asksaveasfilename", lambda **k: str(path))
    app.export_csv()
    with open(path, encoding="utf-8-sig", newline="") as f:
        assert [row["title"] for row in csv.DictReader(f)] == ["A", "B", "C"]


# --- window ---------------------------------------------------------------
def test_long_status_wraps_and_table_scrolls(app):
    app.root.deiconify()
    app.root.geometry("700x500")
    app.status_var.set("BUSCA INCOMPLETA " * 20)
    for _ in range(3):
        app.root.update()
    label = next(w for w in app.progress.master.winfo_children() if w.winfo_class() == "TLabel")
    fits = label.winfo_reqwidth() <= label.winfo_width() and label.winfo_reqheight() <= label.winfo_height()
    app.root.withdraw()
    app.root.geometry("")
    assert fits
    assert app.table.cget("yscrollcommand")


# --- download -------------------------------------------------------------
def download(app, response, path):
    app.session = FakeSession({"http": response})
    result = []
    app.root.after, original = (lambda ms, f, *a: result.extend(a)), app.root.after
    try:
        app._download_worker("http://x", str(path))
    finally:
        app.root.after = original
    return result[0]


def test_download_pdf(app, tmp_path):
    path = tmp_path / "a.pdf"
    assert download(app, FakeResponse(content=b"\r\n%PDF-1.7 body %%EOF\n"), path) is None
    assert path.read_bytes() == b"\r\n%PDF-1.7 body %%EOF\n"
    assert [p.name for p in tmp_path.iterdir()] == ["a.pdf"]


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(content=b"<html>login</html>"),
        FakeResponse(chunks=[b"%PDF-1.7", requests.ConnectionError("cut")]),
        FakeResponse(content=b"%PDF-1.7", headers={"Content-Length": "5000"}),
        FakeResponse(content=b"%PDF-1.7 no size, no end"),
        FakeResponse(content=b"\n<!DOCTYPE html><p>get the %PDF- file %%EOF"),
        FakeResponse(403),
    ],
)
def test_bad_download_keeps_the_existing_file(app, tmp_path, response):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"old")
    assert download(app, response, path)
    assert path.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.pdf"]


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(content=b"%PDF-1.7 %%EOF" + b"\0" * 2000),
        FakeResponse(content=b"%PDF-1.7 no mark", headers={"Content-Length": "16"}),
    ],
)
def test_valid_pdf_is_not_refused(app, tmp_path, response):
    assert download(app, response, tmp_path / "a.pdf") is None


# --- language -------------------------------------------------------------
def test_language_change_keeps_results_and_filters(app):
    app.session = FakeSession(
        {"openalex": FakeResponse(data={"results": [openalex()]}), "arxiv": FakeResponse(500)}
    )
    search(app, ["openalex", "arxiv"])
    app.entry_keyword.insert(0, "yeast")
    app.entry_year_from.insert(0, "2019")
    app.src_vars["doaj"].set(False)
    app._set_lang("en")
    assert len(app.table.get_children()) == 1
    assert (app.entry_keyword.get(), app.entry_year_from.get()) == ("yeast", "2019")
    assert app.src_vars["doaj"].get() is False
    assert app.status_var.get().startswith("1 result(s) | INCOMPLETE SEARCH")


def test_language_is_locked_while_busy(app):
    app._set_busy(True, "...")
    app.lang_var.set("en")
    app._set_lang("en")
    assert (app.lang, app.lang_var.get()) == ("pt", "pt")
    app._set_busy(False)
