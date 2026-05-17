#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Multi-source scientific article search app.

Supports Crossref, PubMed, Semantic Scholar, arXiv, OpenAlex, Europe PMC,
CORE and DOAJ. Results can be exported as CSV or BibTeX, and open-access
PDFs can be downloaded when an API returns a reusable PDF URL.

Pure helpers live in ``helpers.py``. The shared HTTP session (with a polite
``User-Agent``) lives in ``http_client.py``. Long-running operations run on
worker threads so the Tk UI stays responsive.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote
from xml.etree import ElementTree

import bibtexparser
from habanero import Crossref
from pymed import PubMed

from helpers import (
    build_article,
    clean_doi,
    crossref_pdf_url,
    crossref_year,
    dedupe_results,
    first,
    first_pdf_link,
    generate_bib_key,
    identifier_value,
    safe_pdf_filename,
    safe_year,
    year_matches,
)
from http_client import get_session


# =========================
# CONFIG
# =========================
APP_EMAIL = "anselmo.janio@gmail.com"
CORE_API_KEY = os.getenv("CORE_API_KEY", "")
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")

_SCRIPT_DIR = Path(__file__).resolve().parent
LANG_FILE = _SCRIPT_DIR / "idioma.json"
LOG_FILE = _SCRIPT_DIR / "search_article.log"
DEFAULT_LIMIT = 20

# Configure logging once at import. File handler captures every run (append),
# stderr handler is convenient during development. PyInstaller --windowed has
# no stderr, but the file handler still works.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("searchArticle")


# =========================
# TRANSLATIONS
# =========================
def load_translations(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.exception("Failed to load translations from %s", path)
        messagebox.showerror("Error", f"Failed to load translations: {exc}")
        return {"pt": {}, "en": {}}


# =========================
# APP
# =========================
class ArticleSearcherApp:
    """Main application class."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SearchArticle")
        self.trans = load_translations(LANG_FILE)
        self.lang = "pt"
        self.results: list[dict] = []
        self.session = get_session(APP_EMAIL)
        self._busy = False
        self._rebuild_ui()

    # ------------------------------------------------------------------
    # i18n
    # ------------------------------------------------------------------
    def _tr(self, key: str) -> str:
        return self.trans.get(self.lang, {}).get(key, key)

    def _set_lang(self, lang_code: str):
        self.lang = lang_code
        self._rebuild_ui()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _rebuild_ui(self):
        for child in self.root.winfo_children():
            child.destroy()
        self._build_menu()
        self._build_filters()
        self._build_table()
        self._build_statusbar()

    def _build_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label=self._tr("export_csv"), command=self.export_csv)
        file_menu.add_command(label=self._tr("export_bib"), command=self.export_bibtex)
        file_menu.add_command(
            label=self._tr("download_pdf"),
            command=self.download_selected_pdf,
        )
        file_menu.add_separator()
        file_menu.add_command(label=self._tr("exit"), command=self.root.quit)
        menubar.add_cascade(label=self._tr("menu_file"), menu=file_menu)

        lang_menu = tk.Menu(menubar, tearoff=False)
        self.lang_var = tk.StringVar(value=self.lang)
        lang_menu.add_radiobutton(
            label="Português",
            variable=self.lang_var,
            value="pt",
            command=lambda: self._set_lang("pt"),
        )
        lang_menu.add_radiobutton(
            label="English",
            variable=self.lang_var,
            value="en",
            command=lambda: self._set_lang("en"),
        )
        menubar.add_cascade(label=self._tr("menu_lang"), menu=lang_menu)

        self.root.config(menu=menubar)

    def _build_filters(self):
        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill="x")

        for i in range(4):
            frame.columnconfigure(i, weight=1 if i % 2 == 1 else 0)

        ttk.Label(frame, text=self._tr("label_keyword")).grid(
            row=0, column=0, sticky="w", pady=2
        )
        self.entry_keyword = ttk.Entry(frame)
        self.entry_keyword.grid(row=0, column=1, columnspan=3, sticky="we", padx=5)

        ttk.Label(frame, text=self._tr("label_year_from")).grid(
            row=1, column=0, sticky="w", pady=2
        )
        self.entry_year_from = ttk.Entry(frame, width=10)
        self.entry_year_from.grid(row=1, column=1, sticky="w", padx=5)
        ttk.Label(frame, text=self._tr("label_year_to")).grid(
            row=1, column=2, sticky="w", pady=2
        )
        self.entry_year_to = ttk.Entry(frame, width=10)
        self.entry_year_to.grid(row=1, column=3, sticky="w", padx=5)

        ttk.Label(frame, text=self._tr("label_author")).grid(
            row=2, column=0, sticky="w", pady=2
        )
        self.entry_author = ttk.Entry(frame)
        self.entry_author.grid(row=2, column=1, columnspan=3, sticky="we", padx=5)

        sources_frame = ttk.LabelFrame(frame, text=self._tr("label_sources"), padding=8)
        sources_frame.grid(row=3, column=0, columnspan=4, sticky="we", pady=(10, 0))

        sources = [
            "openalex",
            "semantic",
            "europepmc",
            "core",
            "crossref",
            "pubmed",
            "arxiv",
            "doaj",
        ]
        self.src_vars = {}
        for idx, src in enumerate(sources):
            var = tk.BooleanVar(value=src != "core" or bool(CORE_API_KEY))
            cb = ttk.Checkbutton(
                sources_frame,
                text=self._tr(f"src_{src}"),
                variable=var,
            )
            row, col = divmod(idx, 4)
            cb.grid(row=row, column=col, sticky="w", padx=5, pady=2)
            self.src_vars[src] = var

        actions = ttk.Frame(frame)
        actions.grid(row=4, column=0, columnspan=4, sticky="w", pady=10)
        self.btn_search = ttk.Button(
            actions, text=self._tr("btn_search"), command=self.run_search,
        )
        self.btn_search.pack(side="left")
        self.btn_download = ttk.Button(
            actions,
            text=self._tr("download_pdf"),
            command=self.download_selected_pdf,
        )
        self.btn_download.pack(side="left", padx=8)

    def _build_table(self):
        cols = ("title", "author", "year", "source", "pdf")
        self.table = ttk.Treeview(self.root, columns=cols, show="headings")
        widths = {"title": 360, "author": 250, "year": 70, "source": 130, "pdf": 70}
        for col in cols:
            self.table.heading(
                col,
                text=self._tr(f"col_{col}"),
                command=lambda c=col: self.sort_by(c, False),
            )
            self.table.column(col, width=widths.get(col, 160))
        self.table.pack(fill="both", expand=True)

    def _build_statusbar(self):
        bar = ttk.Frame(self.root)
        bar.pack(fill="x", side="bottom")
        self.status_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.status_var, anchor="w").pack(
            side="left", fill="x", expand=True, padx=8, pady=4,
        )
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=140)
        self.progress.pack(side="right", padx=8, pady=4)

    # ------------------------------------------------------------------
    # Table sorting
    # ------------------------------------------------------------------
    def sort_by(self, col: str, descending: bool):
        data = [(self.table.set(k, col), k) for k in self.table.get_children("")]
        data.sort(reverse=descending)
        for idx, (_, key) in enumerate(data):
            self.table.move(key, "", idx)
        self.table.heading(col, command=lambda: self.sort_by(col, not descending))

    # ------------------------------------------------------------------
    # Search — runs on a worker thread; UI updates marshalled via `after`
    # ------------------------------------------------------------------
    def run_search(self):
        if self._busy:
            return
        query = self.entry_keyword.get().strip()
        if not query:
            messagebox.showwarning(self._tr("warning"), self._tr("missing_query"))
            return

        year_from = self.entry_year_from.get().strip() or None
        year_to = self.entry_year_to.get().strip() or None
        author_filter = self.entry_author.get().strip().lower()
        selected_sources = [k for k, v in self.src_vars.items() if v.get()]

        self.results.clear()
        self.table.delete(*self.table.get_children())
        self._set_busy(True, self._tr("status_searching"))

        thread = threading.Thread(
            target=self._search_worker,
            args=(query, year_from, year_to, author_filter, selected_sources),
            daemon=True,
        )
        thread.start()

    def _search_worker(self, query, year_from, year_to, author_filter, selected_sources):
        """Runs on the worker thread. Must NOT touch Tk directly — use root.after."""
        searches = {
            "openalex": self.search_openalex,
            "semantic": self.search_semantic,
            "europepmc": self.search_europepmc,
            "core": self.search_core,
            "crossref": self.search_crossref,
            "pubmed": self.search_pubmed,
            "arxiv": self.search_arxiv,
            "doaj": self.search_doaj,
        }

        collected: list[dict] = []
        for key in selected_sources:
            func = searches.get(key)
            if not func:
                continue
            try:
                data = func(query, year_from, year_to)
            except Exception:
                logger.exception("Erro inesperado em %s", key)
                data = []
            for article in data:
                if author_filter and author_filter not in article["author"].lower():
                    continue
                collected.append(article)

        collected = dedupe_results(collected)
        self._enrich_pdf_urls(collected)
        self.root.after(0, self._on_search_done, collected)

    def _on_search_done(self, collected: list[dict]):
        """Back on the main thread: render results, log BibTeX, clear busy."""
        self.results = collected
        for index, item in enumerate(self.results):
            self.table.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    item["title"],
                    item["author"],
                    item["year"],
                    item["source"],
                    "PDF" if item.get("pdf_url") else "",
                ),
            )
            self._log_bibtex(item)
        self._set_busy(False, self._tr("status_results").format(count=len(self.results)))

    def _set_busy(self, busy: bool, message: str = ""):
        self._busy = busy
        self.status_var.set(message)
        if busy:
            self.btn_search.state(["disabled"])
            self.btn_download.state(["disabled"])
            self.progress.start(80)
        else:
            self.btn_search.state(["!disabled"])
            self.btn_download.state(["!disabled"])
            self.progress.stop()

    def _enrich_pdf_urls(self, articles: list[dict]):
        """Resolve missing PDFs via Unpaywall. Runs on the worker thread."""
        for article in articles:
            if article.get("pdf_url"):
                continue
            doi = clean_doi(article.get("doi"))
            if doi:
                article["pdf_url"] = self.resolve_unpaywall_pdf(doi)

    def _log_bibtex(self, item: dict):
        """Log a single BibTeX-ish dump per result. Useful when debugging."""
        key = generate_bib_key(item)
        logger.info(
            "BibTeX: @article{%s, author=%s, title=%s, year=%s, doi=%s}",
            key, item["author"], item["title"], item["year"], clean_doi(item["doi"]),
        )

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def export_csv(self):
        if not self.results:
            messagebox.showwarning(self._tr("warning"), self._tr("no_data"))
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.results[0].keys())
            writer.writeheader()
            for row in self.results:
                exported = dict(row)
                exported["doi"] = clean_doi(exported.get("doi"))
                writer.writerow(exported)
        messagebox.showinfo(self._tr("success"), self._tr("csv_saved"))

    def export_bibtex(self):
        if not self.results:
            messagebox.showwarning(self._tr("warning"), self._tr("no_data"))
            return
        path = filedialog.asksaveasfilename(defaultextension=".bib")
        if not path:
            return
        db = bibtexparser.bibdatabase.BibDatabase()
        db.entries = []
        for item in self.results:
            entry = {
                "ENTRYTYPE": "article",
                "ID": generate_bib_key(item),
                "author": item["author"],
                "title": item["title"],
                "year": str(item["year"] or ""),
                "doi": clean_doi(item["doi"]),
                "url": item["url"],
            }
            if item.get("pdf_url"):
                entry["file"] = item["pdf_url"]
            db.entries.append(entry)
        with open(path, "w", encoding="utf-8") as bibfile:
            bibfile.write(bibtexparser.dumps(db))
        messagebox.showinfo(self._tr("success"), self._tr("bib_saved"))

    # ------------------------------------------------------------------
    # PDF download — runs on a worker thread
    # ------------------------------------------------------------------
    def download_selected_pdf(self):
        if self._busy:
            return
        selected = self.table.selection()
        if not selected:
            messagebox.showwarning(self._tr("warning"), self._tr("select_article"))
            return
        article = self.results[int(selected[0])]
        pdf_url = article.get("pdf_url")
        if not pdf_url:
            messagebox.showwarning(self._tr("warning"), self._tr("pdf_unavailable"))
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            initialfile=safe_pdf_filename(article),
            filetypes=[("PDF", "*.pdf"), ("All files", "*.*")],
        )
        if not path:
            return

        self._set_busy(True, self._tr("status_downloading"))
        thread = threading.Thread(
            target=self._download_worker,
            args=(pdf_url, path),
            daemon=True,
        )
        thread.start()

    def _download_worker(self, pdf_url: str, path: str):
        error: str | None = None
        try:
            response = self.session.get(pdf_url, timeout=60, stream=True)
            response.raise_for_status()
            with open(path, "wb") as pdf_file:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        pdf_file.write(chunk)
        except Exception as exc:
            logger.exception("Failed to download PDF from %s", pdf_url)
            error = str(exc)
        self.root.after(0, self._on_download_done, error)

    def _on_download_done(self, error: str | None):
        self._set_busy(False, "")
        if error:
            messagebox.showerror(
                self._tr("warning"), f"{self._tr('pdf_error')}: {error}"
            )
        else:
            messagebox.showinfo(self._tr("success"), self._tr("pdf_saved"))

    # ------------------------------------------------------------------
    # Source-specific search methods
    # ------------------------------------------------------------------
    def search_crossref(self, query, year_from=None, year_to=None) -> list:
        logger.info("Crossref query=%r", query)
        cr = Crossref(timeout=60, mailto=APP_EMAIL)
        filters = {}
        if year_from:
            filters["from-pub-date"] = f"{year_from}-01-01"
        if year_to:
            filters["until-pub-date"] = f"{year_to}-12-31"
        try:
            resp = cr.works(query=query, filter=filters, limit=DEFAULT_LIMIT)
        except Exception:
            logger.exception("Crossref error")
            return []
        items = resp["message"]["items"]
        logger.info("Crossref: %d articles", len(items))
        out = []
        for item in items:
            out.append(
                build_article(
                    title=first(item.get("title")),
                    author=", ".join(a.get("family", "") for a in item.get("author", [])),
                    doi=item.get("DOI", ""),
                    year=crossref_year(item),
                    url=item.get("URL", ""),
                    source="Crossref",
                    pdf_url=crossref_pdf_url(item),
                )
            )
        return out

    def search_pubmed(self, query, year_from=None, year_to=None) -> list:
        logger.info("PubMed query=%r", query)
        pubmed = PubMed(tool="SearchArticle", email=APP_EMAIL)
        out = []
        try:
            articles = pubmed.query(query, max_results=DEFAULT_LIMIT)
            for article in articles:
                year = article.publication_date.year if article.publication_date else None
                if not year_matches(year, year_from, year_to):
                    continue
                authors = ", ".join(
                    f"{a['lastname']} {a.get('firstname', '')}"
                    if isinstance(a, dict)
                    else str(a)
                    for a in article.authors
                )
                pubmed_id = article.pubmed_id.split()[0] if article.pubmed_id else ""
                out.append(
                    build_article(
                        title=article.title or "",
                        author=authors,
                        doi=article.doi or "",
                        year=year,
                        url=f"https://pubmed.ncbi.nlm.nih.gov/{pubmed_id}/"
                        if pubmed_id
                        else "",
                        source="PubMed",
                    )
                )
        except Exception:
            logger.exception("PubMed error")
            return []
        logger.info("PubMed: %d articles", len(out))
        return out

    def search_semantic(self, query, year_from=None, year_to=None) -> list:
        logger.info("Semantic Scholar query=%r", query)
        url = "https://api.semanticscholar.org/graph/v1/paper/search"
        params = {
            "query": query,
            "limit": DEFAULT_LIMIT,
            "fields": "title,authors,year,url,externalIds,openAccessPdf",
        }
        headers = {}
        if SEMANTIC_SCHOLAR_API_KEY:
            headers["x-api-key"] = SEMANTIC_SCHOLAR_API_KEY
        try:
            resp = self.session.get(url, params=params, headers=headers, timeout=30)
            if resp.status_code == 429:
                logger.warning("Semantic Scholar rate-limited (HTTP 429)")
                return []
            resp.raise_for_status()
            data = resp.json().get("data", [])
        except Exception:
            logger.exception("Semantic Scholar error")
            return []
        out = []
        for paper in data:
            year = paper.get("year")
            if not year_matches(year, year_from, year_to):
                continue
            pdf = paper.get("openAccessPdf") or {}
            out.append(
                build_article(
                    title=paper.get("title", ""),
                    author=", ".join(a.get("name", "") for a in paper.get("authors", [])),
                    doi=paper.get("externalIds", {}).get("DOI", ""),
                    year=year,
                    url=paper.get("url", ""),
                    source="Semantic Scholar",
                    pdf_url=pdf.get("url", ""),
                )
            )
        logger.info("Semantic Scholar: %d articles", len(out))
        return out

    def search_arxiv(self, query, year_from=None, year_to=None) -> list:
        logger.info("arXiv query=%r", query)
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": DEFAULT_LIMIT,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        try:
            resp = self.session.get("https://export.arxiv.org/api/query", params=params, timeout=30)
            resp.raise_for_status()
            root = ElementTree.fromstring(resp.content)
        except Exception:
            logger.exception("arXiv error")
            return []
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entries = []
        for item in root.findall("atom:entry", ns):
            title = item.find("atom:title", ns).text.strip().replace("\n", " ")
            authors = [
                author.find("atom:name", ns).text
                for author in item.findall("atom:author", ns)
            ]
            published = item.find("atom:published", ns).text[:4]
            if not year_matches(published, year_from, year_to):
                continue
            article_url = item.find("atom:id", ns).text
            pdf_url = article_url.replace("/abs/", "/pdf/") + ".pdf"
            entries.append(
                build_article(
                    title=title,
                    author=", ".join(authors),
                    year=published,
                    url=article_url,
                    source="arXiv",
                    pdf_url=pdf_url,
                )
            )
        logger.info("arXiv: %d articles", len(entries))
        return entries

    def search_openalex(self, query, year_from=None, year_to=None) -> list:
        logger.info("OpenAlex query=%r", query)
        filters = []
        if year_from:
            filters.append(f"from_publication_date:{year_from}-01-01")
        if year_to:
            filters.append(f"to_publication_date:{year_to}-12-31")
        params = {
            "search": query,
            "per-page": DEFAULT_LIMIT,
            "mailto": APP_EMAIL,
        }
        if filters:
            params["filter"] = ",".join(filters)
        try:
            resp = self.session.get("https://api.openalex.org/works", params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json().get("results", [])
        except Exception:
            logger.exception("OpenAlex error")
            return []
        out = []
        for work in data:
            best_oa = work.get("best_oa_location") or {}
            authors = ", ".join(
                item.get("author", {}).get("display_name", "")
                for item in work.get("authorships", [])
            )
            out.append(
                build_article(
                    title=work.get("display_name", ""),
                    author=authors,
                    doi=work.get("doi", ""),
                    year=work.get("publication_year"),
                    url=work.get("primary_location", {}).get("landing_page_url")
                    or work.get("id", ""),
                    source="OpenAlex",
                    pdf_url=best_oa.get("pdf_url", ""),
                )
            )
        logger.info("OpenAlex: %d articles", len(out))
        return out

    def search_europepmc(self, query, year_from=None, year_to=None) -> list:
        logger.info("Europe PMC query=%r", query)
        parts = [query]
        if year_from or year_to:
            start = year_from or "1800"
            end = year_to or "3000"
            parts.append(f"FIRST_PDATE:[{start}-01-01 TO {end}-12-31]")
        params = {
            "query": " AND ".join(parts),
            "format": "json",
            "pageSize": DEFAULT_LIMIT,
            "resultType": "core",
        }
        try:
            resp = self.session.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json().get("resultList", {}).get("result", [])
        except Exception:
            logger.exception("Europe PMC error")
            return []
        out = []
        for item in data:
            links = item.get("fullTextUrlList", {}).get("fullTextUrl", [])
            pdf_url = first_pdf_link(links)
            pmcid = item.get("pmcid", "")
            article_url = (
                f"https://europepmc.org/article/PMC/{pmcid.removeprefix('PMC')}"
                if pmcid
                else item.get("doi", "")
            )
            out.append(
                build_article(
                    title=item.get("title", ""),
                    author=item.get("authorString", ""),
                    doi=item.get("doi", ""),
                    year=item.get("pubYear", ""),
                    url=article_url,
                    source="Europe PMC",
                    pdf_url=pdf_url,
                )
            )
        logger.info("Europe PMC: %d articles", len(out))
        return out

    def search_core(self, query, year_from=None, year_to=None) -> list:
        logger.info("CORE query=%r", query)
        if not CORE_API_KEY:
            logger.info("CORE skipped: CORE_API_KEY not set.")
            return []
        url = "https://api.core.ac.uk/v3/search/works"
        payload = {"q": query, "limit": DEFAULT_LIMIT, "offset": 0}
        headers = {"Authorization": f"Bearer {CORE_API_KEY}"}
        try:
            resp = self.session.post(url, json=payload, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json().get("results", [])
        except Exception:
            logger.exception("CORE error")
            return []
        out = []
        for item in data:
            year = safe_year(item.get("yearPublished") or item.get("publishedDate", "")[:4])
            if not year_matches(year, year_from, year_to):
                continue
            download_url = item.get("downloadUrl") or item.get("fullTextLink", "")
            out.append(
                build_article(
                    title=item.get("title", ""),
                    author=", ".join(item.get("authors") or []),
                    doi=item.get("doi", ""),
                    year=year,
                    url=item.get("sourceFulltextUrls", [""])[0]
                    if item.get("sourceFulltextUrls")
                    else item.get("repositoryDocument", {}).get("url", ""),
                    source="CORE",
                    pdf_url=download_url if str(download_url).lower().endswith(".pdf") else "",
                )
            )
        logger.info("CORE: %d articles", len(out))
        return out

    def search_doaj(self, query, year_from=None, year_to=None) -> list:
        logger.info("DOAJ query=%r", query)
        url = f"https://doaj.org/api/search/articles/{quote(query)}"
        params = {"pageSize": DEFAULT_LIMIT}
        try:
            resp = self.session.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json().get("results", [])
        except Exception:
            logger.exception("DOAJ error")
            return []
        out = []
        for record in data:
            bibjson = record.get("bibjson", {})
            year = safe_year(bibjson.get("year"))
            if not year_matches(year, year_from, year_to):
                continue
            links = bibjson.get("link", [])
            pdf_url = first_pdf_link(links)
            article_url = first([link.get("url") for link in links if link.get("url")])
            out.append(
                build_article(
                    title=bibjson.get("title", ""),
                    author=", ".join(a.get("name", "") for a in bibjson.get("author", [])),
                    doi=identifier_value(bibjson.get("identifier", []), "doi"),
                    year=year,
                    url=article_url,
                    source="DOAJ",
                    pdf_url=pdf_url,
                )
            )
        logger.info("DOAJ: %d articles", len(out))
        return out

    def resolve_unpaywall_pdf(self, doi: str) -> str:
        try:
            resp = self.session.get(
                f"https://api.unpaywall.org/v2/{doi}",
                params={"email": APP_EMAIL},
                timeout=20,
            )
            if resp.status_code == 404:
                return ""
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            logger.debug("Unpaywall lookup failed for %s", doi)
            return ""
        best = data.get("best_oa_location") or {}
        return best.get("url_for_pdf") or ""


def main():
    root = tk.Tk()
    ArticleSearcherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
