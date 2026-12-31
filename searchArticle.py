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
import logging.handlers
import os
import re
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote
from xml.etree import ElementTree

import truststore

# Check HTTPS with the system certificates: an antivirus that inspects the traffic
# installs its own there. Must run before the HTTP libraries are imported.
truststore.inject_into_ssl()

import bibtexparser  # noqa: E402
import requests  # noqa: E402

from helpers import (  # noqa: E402
    arxiv_query,
    author_matches,
    author_words,
    bibtex_authors,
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
    person_name,
    safe_pdf_filename,
    safe_year,
    unique_bib_keys,
    year_matches,
    year_range_error,
)
from http_client import get_session  # noqa: E402


# =========================
# CONFIG
# =========================
# Optional contact sent to the sources; Unpaywall only answers when there is one.
APP_EMAIL = os.getenv("SEARCH_ARTICLE_EMAIL", "").strip()
CORE_API_KEY = os.getenv("CORE_API_KEY", "")
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")

_SCRIPT_DIR = Path(__file__).resolve().parent
LANG_FILE = _SCRIPT_DIR / "idioma.json"
LOG_FILE = _SCRIPT_DIR / "search_article.log"
LOG_MAX_BYTES = 1_000_000
LOG_BACKUPS = 3
DEFAULT_LIMIT = 20
MAX_RETRY_WAIT_S = 10
UNPAYWALL_WORKERS = 4
# The timeout of requests restarts at every byte received; these are the total limits.
SOURCE_LIMIT_S = 90
UNPAYWALL_LIMIT_S = 60
# Sources that can search by author; the others are asked for more records instead.
AUTHOR_SOURCES = ("openalex", "europepmc", "crossref", "pubmed", "arxiv", "doaj")
WIDE_LIMIT = 100
ARXIV_PAUSE_S = 3  # arXiv asks for this pause between two requests
PDF_TAIL_BYTES = 4096
# Internal fields, not exported to CSV.
INTERNAL_FIELDS = ("authors", "publisher_pdf")


def log_handlers(path: Path) -> list[logging.Handler]:
    """stderr plus a log file of bounded size, when the folder can be written."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        handlers.append(
            logging.handlers.RotatingFileHandler(
                path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
            )
        )
    except OSError:
        pass  # A read-only folder must not keep the app from opening.
    return handlers


# Configure logging once at import. File handler captures every run (append),
# stderr handler is convenient during development. PyInstaller --windowed has
# no stderr, but the file handler still works.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    handlers=log_handlers(LOG_FILE),
)
logger = logging.getLogger("searchArticle")


class SourceError(Exception):
    """A source could not answer; ``reason`` is a key of idioma.json."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class NotPdfError(Exception):
    """The downloaded content is not a PDF."""


def failure_reason(exc: Exception) -> str:
    """Translate an exception into the reason key shown to the user."""
    if isinstance(exc, SourceError):
        return exc.reason
    if isinstance(exc, requests.Timeout):
        return "reason_timeout"
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return "reason_rate_limit" if status == 429 else "reason_error"


def run_parallel(function, items: list, workers: int, limit_s: float) -> list:
    """``function`` of each item, in order; None for what did not finish in ``limit_s``.

    The threads are daemons and are left behind after the limit, so a silent server
    holds neither the search nor the closing of the app.
    """
    results = [None] * len(items)
    pending = iter(enumerate(items))
    lock = threading.Lock()
    deadline = time.monotonic() + limit_s

    def work():
        while time.monotonic() < deadline:
            with lock:
                index, item = next(pending, (None, None))
            if index is None:
                return
            results[index] = function(item)

    threads = [threading.Thread(target=work, daemon=True) for _ in range(min(workers, len(items)))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0, deadline - time.monotonic()))
    return list(results)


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
        self._unreadable: dict[str, int] = {}
        self._unpaywall_skipped = False
        self._status: tuple[str, dict] = ("", {})
        self._failures: dict[str, str] = {}
        self._rebuild_ui()

    # ------------------------------------------------------------------
    # i18n
    # ------------------------------------------------------------------
    def _tr(self, key: str) -> str:
        return self.trans.get(self.lang, {}).get(key, key)

    def _set_lang(self, lang_code: str):
        if self._busy:
            # Rebuilding now would lose the progress bar and the busy state.
            self.lang_var.set(self.lang)
            return
        entries = (self.entry_keyword, self.entry_year_from, self.entry_year_to, self.entry_author)
        texts = [entry.get() for entry in entries]
        sources = {key: var.get() for key, var in self.src_vars.items()}
        self.lang = lang_code
        self._rebuild_ui()
        entries = (self.entry_keyword, self.entry_year_from, self.entry_year_to, self.entry_author)
        for entry, text in zip(entries, texts):
            entry.insert(0, text)
        for key, value in sources.items():
            self.src_vars[key].set(value)
        self._fill_table()
        self.status_var.set(self._status_text())

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _rebuild_ui(self):
        for child in self.root.winfo_children():
            child.destroy()
        self._build_menu()
        self._build_filters()
        # Before the table, so that a small window shrinks the table and not the status.
        self._build_statusbar()
        self._build_table()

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
            var = tk.BooleanVar(value=True)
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
        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(frame, columns=cols, show="headings")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        widths = {"title": 360, "author": 250, "year": 70, "source": 130, "pdf": 70}
        for col in cols:
            self.table.heading(
                col,
                text=self._tr(f"col_{col}"),
                command=lambda c=col: self.sort_by(c, False),
            )
            self.table.column(col, width=widths.get(col, 160))
        self.table.pack(side="left", fill="both", expand=True)

    def _build_statusbar(self):
        bar = ttk.Frame(self.root)
        bar.pack(fill="x", side="bottom")
        self.status_var = tk.StringVar(value="")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=140)
        self.progress.pack(side="right", padx=8, pady=4)
        # A long status (many sources failed) wraps instead of being cut.
        label = ttk.Label(bar, textvariable=self.status_var, anchor="w", wraplength=600)
        label.pack(side="left", fill="x", expand=True, padx=8, pady=4)
        label.bind("<Configure>", lambda event: label.configure(wraplength=event.width))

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
        if year_range_error(year_from, year_to):
            messagebox.showwarning(self._tr("warning"), self._tr("invalid_year"))
            return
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

        self._unreadable = {}
        keys = [key for key in selected_sources if key in searches]
        found: dict[str, list[dict]] = {key: [] for key in keys}

        def run_source(key):
            # The search without the author comes too: it finds names that the source
            # does not match, such as part of a family name.
            authors = [author_filter, ""] if author_words(author_filter) and key in AUTHOR_SOURCES else [author_filter]
            try:
                for n, author in enumerate(authors):
                    if n and key == "arxiv":
                        time.sleep(ARXIV_PAUSE_S)
                    found[key] += searches[key](query, year_from, year_to, author)
                return ""
            except Exception as exc:
                logger.exception("Search failed in %s", key)
                return failure_reason(exc)

        # Each source is a different server, so all of them can run at once. The order of
        # the sources is kept, because dedupe_results depends on it.
        reasons = run_parallel(run_source, keys, len(searches), SOURCE_LIMIT_S)

        collected: list[dict] = []
        failures: dict[str, str] = {}
        for key, reason in zip(keys, reasons):
            if reason is None:
                logger.warning("%s did not finish in %ss", key, SOURCE_LIMIT_S)
                reason = "reason_timeout"
            if reason:
                failures[key] = reason
            for article in list(found[key]):
                if author_filter and not author_matches(article, author_filter):
                    continue
                collected.append(article)

        collected = dedupe_results(collected)
        self._enrich_pdf_urls(collected)
        self.root.after(0, self._on_search_done, collected, failures)

    def _on_search_done(self, collected: list[dict], failures: dict[str, str]):
        """Back on the main thread: render results, log BibTeX, clear busy."""
        self.results = collected
        self._failures = failures
        self._status = ("status_results", {"count": len(collected)})
        self._fill_table()
        for item in self.results:
            self._log_bibtex(item)
        self._set_busy(False, self._status_text())

    def _status_text(self) -> str:
        """Result count plus the sources that failed, so a partial search is visible."""
        key, values = self._status
        if not key:
            return ""
        parts = [self._tr(key).format(**values)]
        if self._failures:
            names = ", ".join(
                f"{self._tr(f'src_{src}')} ({self._tr(reason)})"
                for src, reason in self._failures.items()
            )
            parts.append(self._tr("status_failed").format(sources=names))
        unreadable = sum(self._unreadable.values())
        if unreadable:
            parts.append(self._tr("status_unreadable").format(count=unreadable))
        if self._unpaywall_skipped:
            parts.append(self._tr("status_no_email"))
        return " | ".join(parts)

    def _fill_table(self):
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
        # Crossref links are often paywalled: look for the open version first and
        # keep the publisher link only when there is none.
        pending = [
            article
            for article in articles
            if clean_doi(article.get("doi"))
            and (not article.get("pdf_url") or article.get("publisher_pdf"))
        ]
        self._unpaywall_skipped = bool(pending) and not APP_EMAIL
        if self._unpaywall_skipped:
            return
        dois = [clean_doi(article["doi"]) for article in pending]
        urls = run_parallel(self.resolve_unpaywall_pdf, dois, UNPAYWALL_WORKERS, UNPAYWALL_LIMIT_S)
        for article, url in zip(pending, urls):
            if url:
                article["pdf_url"] = url
                article["publisher_pdf"] = False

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
    def _results_on_screen(self) -> list[dict]:
        """Results in the order the table shows, which the user may have sorted."""
        return [self.results[int(row)] for row in self.table.get_children()]

    def _export_failed(self, exc: OSError):
        logger.error("Export failed: %s", exc)
        messagebox.showerror(self._tr("warning"), f"{self._tr('export_error')}\n\n{exc}")

    def export_csv(self):
        if not self.results:
            messagebox.showwarning(self._tr("warning"), self._tr("no_data"))
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv")
        if not path:
            return
        try:
            # The BOM is what makes Excel read the accents as UTF-8.
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                fields = [key for key in self.results[0] if key not in INTERNAL_FIELDS]
                writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                for row in self._results_on_screen():
                    exported = dict(row)
                    exported["doi"] = clean_doi(exported.get("doi"))
                    writer.writerow(exported)
        except OSError as exc:
            self._export_failed(exc)
            return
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
        results = self._results_on_screen()
        for item, bib_key in zip(results, unique_bib_keys(results)):
            entry = {
                "ENTRYTYPE": "article",
                "ID": bib_key,
                "author": latex_escape(bibtex_authors(item)),
                "title": latex_escape(item["title"]),
                "year": str(item["year"] or ""),
                "doi": clean_doi(item["doi"]),
                "url": item["url"],
            }
            if item.get("pdf_url"):
                entry["file"] = item["pdf_url"]
            db.entries.append(entry)
        try:
            with open(path, "w", encoding="utf-8") as bibfile:
                bibfile.write(bibtexparser.dumps(db))
        except OSError as exc:
            self._export_failed(exc)
            return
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
            self._download_pdf(pdf_url, path)
        except NotPdfError:
            logger.warning("Content is not a PDF: %s", pdf_url)
            error = self._tr("pdf_not_pdf")
        except Exception as exc:
            logger.exception("Failed to download PDF from %s", pdf_url)
            error = str(exc)
        self.root.after(0, self._on_download_done, error)

    def _download_pdf(self, pdf_url: str, path: str):
        """Download beside ``path`` and only replace it after a complete, real PDF."""
        fd, partial = tempfile.mkstemp(suffix=".part", dir=os.path.dirname(os.path.abspath(path)))
        try:
            with os.fdopen(fd, "wb") as pdf_file:
                response = self.session.get(pdf_url, timeout=60, stream=True)
                response.raise_for_status()
                head = tail = b""
                size = 0
                for chunk in response.iter_content(chunk_size=8192):
                    size += len(chunk)
                    if len(head) < 1024:
                        head += chunk
                    tail = (tail + chunk)[-PDF_TAIL_BYTES:]
                    pdf_file.write(chunk)
            # The header may come after some junk, within the first 1024 bytes.
            is_html = re.match(rb"(\xef\xbb\xbf)?\s*<(!doctype|!--|html|head|\?xml)", head, re.IGNORECASE)
            if is_html or b"%PDF-" not in head[:1024]:
                raise NotPdfError(pdf_url)
            expected = response.headers.get("Content-Length", "")
            encoded = response.headers.get("Content-Encoding", "identity") != "identity"
            if expected.isdigit() and not encoded:
                if size < int(expected):
                    raise OSError(f"incomplete download: {size} of {expected} bytes")
            elif b"%%EOF" not in tail:
                # Without the size, only the end mark tells; some bytes may follow it.
                raise OSError(f"incomplete download: {size} bytes, without the end of the PDF")
            os.replace(partial, path)
        except BaseException:
            Path(partial).unlink(missing_ok=True)
            raise

    def _on_download_done(self, error: str | None):
        self._set_busy(False, self._status_text())
        if error:
            messagebox.showerror(
                self._tr("warning"), f"{self._tr('pdf_error')}: {error}"
            )
        else:
            messagebox.showinfo(self._tr("success"), self._tr("pdf_saved"))

    # ------------------------------------------------------------------
    # Source-specific search methods
    #
    # They raise when the source fails: an empty list means "no results". ``author``
    # goes into the query where the source accepts it; _search_worker checks it again.
    # ------------------------------------------------------------------
    def _request(self, method: str, url: str, **kwargs):
        """HTTP call that waits and tries again (twice) on a rate limit."""
        for wait in (1, 3, None):
            resp = self.session.request(method, url, **kwargs)
            if resp.status_code != 429 or wait is None:
                break
            retry_after = resp.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            if wait > MAX_RETRY_WAIT_S:
                break
            logger.warning("Rate-limited (HTTP 429) by %s; retrying in %ss", url, wait)
            time.sleep(wait)
        return resp

    def _get_json(self, method: str, url: str, **kwargs) -> dict:
        resp = self._request(method, url, **kwargs)
        resp.raise_for_status()
        return resp.json() or {}

    def _convert(self, source: str, records, convert) -> list:
        """Convert each record on its own, so one bad record does not drop the source."""
        out = []
        for record in records:
            try:
                article = convert(record)
            except Exception:
                logger.exception("%s: unreadable record skipped", source)
                self._unreadable[source] = self._unreadable.get(source, 0) + 1
                continue
            if article:
                out.append(article)
        logger.info("%s: %d articles", source, len(out))
        return out

    def search_crossref(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("Crossref query=%r", query)
        filters = []
        if year_from:
            filters.append(f"from-pub-date:{year_from}-01-01")
        if year_to:
            filters.append(f"until-pub-date:{year_to}-12-31")
        # Crossref filters by the first date, which may be the year before the one shown.
        params = {"query": query, "rows": 2 * DEFAULT_LIMIT if filters else DEFAULT_LIMIT}
        if filters:
            params["filter"] = ",".join(filters)
        if author:
            params["query.author"] = " ".join(author_words(author))
        resp = self._get_json("GET", "https://api.crossref.org/works", params=params, timeout=60)

        def convert(item):
            year = crossref_year(item)
            if not year_matches(year, year_from, year_to):
                return None
            return build_article(
                title=first(item.get("title")),
                authors=[
                    person_name(a.get("family"), a.get("given"), a.get("name"))
                    for a in item.get("author") or []
                ],
                doi=item.get("DOI"),
                year=year,
                url=item.get("URL"),
                source="Crossref",
                pdf_url=crossref_pdf_url(item),
                publisher_pdf=True,
            )

        items = (resp.get("message") or {}).get("items") or []
        return self._convert("Crossref", items, convert)[:DEFAULT_LIMIT]

    def search_pubmed(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("PubMed query=%r", query)
        base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        common = {"tool": "SearchArticle", "db": "pubmed"}
        if APP_EMAIL:
            common["email"] = APP_EMAIL
        if author:
            query = f"({query}) AND ({' '.join(author_words(author))}[Author])"
        if year_from or year_to:
            start = f"{year_from or 1800}/01/01"
            end = f"{year_to or 3000}/12/31"
            query = f'({query}) AND ("{start}"[Date - Publication] : "{end}"[Date - Publication])'
        # PubMed also accepts the online date, which may be a year before the issue. The
        # year shown is filtered below, so ask for more records when there is a range.
        limit = WIDE_LIMIT if year_from or year_to else DEFAULT_LIMIT
        params = {**common, "term": query, "retmax": limit, "retmode": "json"}
        answer = self._get_json("GET", f"{base}/esearch.fcgi", params=params, timeout=30)
        answer = answer.get("esearchresult") or {}
        if "ERROR" in answer or "idlist" not in answer:
            raise SourceError("reason_error")
        if not answer["idlist"]:
            return []
        params = {**common, "id": ",".join(answer["idlist"]), "retmode": "xml"}
        resp = self._request("GET", f"{base}/efetch.fcgi", params=params, timeout=30)
        resp.raise_for_status()
        root = ElementTree.fromstring(resp.content)

        def convert(record):
            def text(*paths):
                """Whole text of the first path found, with what is inside <i> or <sub>."""
                for path in paths:
                    node = record.find(path)
                    value = "".join(node.itertext()).strip() if node is not None else ""
                    if value:
                        return value
                return ""

            # Prefer the year of the journal issue to the day the record entered PubMed.
            year = safe_year(
                text(
                    ".//JournalIssue/PubDate/Year",
                    ".//JournalIssue/PubDate/MedlineDate",
                    ".//Book/PubDate/Year",
                    ".//PubMedPubDate[@PubStatus='pubmed']/Year",
                )[:4]
            )
            if not year_matches(year, year_from, year_to):
                return None
            authors = record.find(".//AuthorList")
            pubmed_id = text(".//PMID")
            return build_article(
                title=text(".//ArticleTitle", ".//BookTitle"),
                authors=[
                    person_name(
                        a.findtext("LastName"),
                        a.findtext("ForeName") or a.findtext("Initials"),
                        a.findtext("CollectiveName"),
                    )
                    for a in (authors if authors is not None else [])
                ],
                # The full paths leave out the DOIs of the references.
                doi=text(
                    "./PubmedData/ArticleIdList/ArticleId[@IdType='doi']",
                    ".//ELocationID[@EIdType='doi']",
                    "./BookDocument/ArticleIdList/ArticleId[@IdType='doi']",
                ),
                year=year,
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pubmed_id}/" if pubmed_id else "",
                source="PubMed",
            )

        return self._convert("PubMed", list(root), convert)[:DEFAULT_LIMIT]

    def search_semantic(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("Semantic Scholar query=%r", query)
        params = {
            "query": query,
            "limit": WIDE_LIMIT if author else DEFAULT_LIMIT,
            "fields": "title,authors,year,url,externalIds,openAccessPdf",
        }
        if year_from or year_to:
            params["year"] = f"{year_from or ''}-{year_to or ''}"
        headers = {}
        if SEMANTIC_SCHOLAR_API_KEY:
            headers["x-api-key"] = SEMANTIC_SCHOLAR_API_KEY
        data = self._get_json(
            "GET",
            "https://api.semanticscholar.org/graph/v1/paper/search",
            params=params,
            headers=headers,
            timeout=30,
        )

        def convert(paper):
            year = paper.get("year")
            if not year_matches(year, year_from, year_to):
                return None
            return build_article(
                title=paper.get("title"),
                authors=[person_name(name=a.get("name")) for a in paper.get("authors") or []],
                doi=(paper.get("externalIds") or {}).get("DOI"),
                year=year,
                url=paper.get("url"),
                source="Semantic Scholar",
                pdf_url=(paper.get("openAccessPdf") or {}).get("url"),
            )

        return self._convert("Semantic Scholar", data.get("data") or [], convert)

    def search_arxiv(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("arXiv query=%r", query)
        search_query = arxiv_query(query)
        if author:
            search_query = f'({search_query}) AND au:"{" ".join(author_words(author))}"'
        if year_from or year_to:
            start = f"{year_from or 1900}01010000"
            end = f"{year_to or 2999}12312359"
            search_query = f"({search_query}) AND submittedDate:[{start} TO {end}]"
        params = {
            "search_query": search_query,
            "start": 0,
            "max_results": DEFAULT_LIMIT,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        resp = self._request("GET", "https://export.arxiv.org/api/query", params=params, timeout=30)
        resp.raise_for_status()
        root = ElementTree.fromstring(resp.content)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        if root.tag != "{http://www.w3.org/2005/Atom}feed":
            raise SourceError("reason_error")  # e.g. the login page of a network

        def convert(item):
            published = item.findtext("atom:published", "", ns)[:4]
            if not year_matches(published, year_from, year_to):
                return None
            article_url = item.findtext("atom:id", "", ns)
            return build_article(
                title=item.findtext("atom:title", "", ns),
                authors=[
                    person_name(name=author.findtext("atom:name", "", ns))
                    for author in item.findall("atom:author", ns)
                ],
                year=published,
                url=article_url,
                source="arXiv",
                pdf_url=article_url.replace("/abs/", "/pdf/") + ".pdf" if article_url else "",
            )

        return self._convert("arXiv", root.findall("atom:entry", ns), convert)

    def search_openalex(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("OpenAlex query=%r", query)
        filters = []
        if year_from:
            filters.append(f"from_publication_date:{year_from}-01-01")
        if year_to:
            filters.append(f"to_publication_date:{year_to}-12-31")
        if author:
            filters.append(f"raw_author_name.search:{' '.join(author_words(author))}")
        params = {
            "search": query,
            "per-page": DEFAULT_LIMIT,
        }
        if APP_EMAIL:
            params["mailto"] = APP_EMAIL
        if filters:
            params["filter"] = ",".join(filters)
        data = self._get_json("GET", "https://api.openalex.org/works", params=params, timeout=30)

        def convert(work):
            return build_article(
                title=work.get("display_name"),
                authors=[
                    person_name(name=(item.get("author") or {}).get("display_name"))
                    for item in work.get("authorships") or []
                ],
                doi=work.get("doi"),
                year=work.get("publication_year"),
                url=(work.get("primary_location") or {}).get("landing_page_url") or work.get("id"),
                source="OpenAlex",
                pdf_url=(work.get("best_oa_location") or {}).get("pdf_url"),
            )

        return self._convert("OpenAlex", data.get("results") or [], convert)

    def search_europepmc(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("Europe PMC query=%r", query)
        if author:
            query = f'({query}) AND AUTH:"{" ".join(author_words(author))}"'
        if year_from or year_to:
            # PUB_YEAR is the year shown in the table; FIRST_PDATE may be the year before.
            # Without parentheses, an OR in the query would escape the date filter.
            query = f"({query}) AND PUB_YEAR:[{year_from or 1800} TO {year_to or 3000}]"
        params = {
            "query": query,
            "format": "json",
            "pageSize": DEFAULT_LIMIT,
            "resultType": "core",
        }
        data = self._get_json(
            "GET",
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
            params=params,
            timeout=30,
        )

        def convert(item):
            links = (item.get("fullTextUrlList") or {}).get("fullTextUrl")
            pmcid = item.get("pmcid") or ""
            doi = clean_doi(item.get("doi"))
            article_url = ""
            if pmcid:
                article_url = f"https://europepmc.org/article/PMC/{pmcid.removeprefix('PMC')}"
            elif doi:
                article_url = f"https://doi.org/{quote(doi)}"
            authors = [
                person_name(
                    a.get("lastName"),
                    a.get("firstName") or a.get("initials"),
                    a.get("fullName") or a.get("collectiveName"),
                )
                for a in (item.get("authorList") or {}).get("author") or []
            ]
            if not authors:
                # "Silva J, Souza AB." -> "Silva, J", "Souza, AB"
                names = (item.get("authorString") or "").rstrip(". ").split(", ")
                authors = [", ".join(name.rsplit(" ", 1)) for name in names]
            return build_article(
                title=item.get("title"),
                authors=authors,
                doi=item.get("doi"),
                year=item.get("pubYear"),
                url=article_url,
                source="Europe PMC",
                pdf_url=first_pdf_link(links),
            )

        records = (data.get("resultList") or {}).get("result") or []
        return self._convert("Europe PMC", records, convert)

    def search_core(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("CORE query=%r", query)
        # The year and the author are filtered here, so ask for more records.
        limit = WIDE_LIMIT if year_from or year_to or author else DEFAULT_LIMIT
        # The key is optional: without it CORE answers with a lower rate limit.
        headers = {"Authorization": f"Bearer {CORE_API_KEY}"} if CORE_API_KEY else {}
        try:
            data = self._get_json(
                "POST",
                "https://api.core.ac.uk/v3/search/works",
                json={"q": query, "limit": limit, "offset": 0},
                headers=headers,
                timeout=30,
            )
        except requests.HTTPError as exc:
            if not CORE_API_KEY and failure_reason(exc) == "reason_rate_limit":
                raise SourceError("reason_rate_limit_no_key") from exc
            raise

        def convert(item):
            year = safe_year(item.get("yearPublished") or (item.get("publishedDate") or "")[:4])
            if not year_matches(year, year_from, year_to):
                return None
            download_url = item.get("downloadUrl") or item.get("fullTextLink") or ""
            return build_article(
                title=item.get("title"),
                authors=[
                    person_name(name=a.get("name") if isinstance(a, dict) else a)
                    for a in item.get("authors") or []
                ],
                doi=item.get("doi"),
                year=year,
                url=first(item.get("sourceFulltextUrls"))
                or (item.get("repositoryDocument") or {}).get("url"),
                source="CORE",
                pdf_url=download_url if str(download_url).lower().endswith(".pdf") else "",
            )

        articles = self._convert("CORE", data.get("results") or [], convert)
        return articles if author else articles[:DEFAULT_LIMIT]

    def search_doaj(self, query, year_from=None, year_to=None, author="") -> list:
        logger.info("DOAJ query=%r", query)
        if author:
            names = " AND ".join(f'"{word}"' for word in author_words(author))
            query = f"({query}) AND bibjson.author.name:({names})"
        if year_from or year_to:
            query = f"({query}) AND bibjson.year:[{year_from or 1800} TO {year_to or 3000}]"
        data = self._get_json(
            "GET",
            f"https://doaj.org/api/search/articles/{quote(query)}",
            params={"pageSize": DEFAULT_LIMIT},
            timeout=30,
        )

        def convert(record):
            bibjson = record.get("bibjson") or {}
            year = safe_year(bibjson.get("year"))
            if not year_matches(year, year_from, year_to):
                return None
            links = bibjson.get("link") or []
            return build_article(
                title=bibjson.get("title"),
                authors=[person_name(name=a.get("name")) for a in bibjson.get("author") or []],
                doi=identifier_value(bibjson.get("identifier"), "doi"),
                year=year,
                url=first([link.get("url") for link in links if link.get("url")]),
                source="DOAJ",
                pdf_url=first_pdf_link(links),
            )

        return self._convert("DOAJ", data.get("results") or [], convert)

    def resolve_unpaywall_pdf(self, doi: str) -> str:
        try:
            resp = self._request(
                "GET",
                f"https://api.unpaywall.org/v2/{quote(doi)}",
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
