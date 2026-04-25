#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Multi-source scientific article search app.

Supports Crossref, PubMed, Semantic Scholar, arXiv, OpenAlex, Europe PMC,
CORE and DOAJ. Results can be exported as CSV or BibTeX, and open-access
PDFs can be downloaded when an API returns a reusable PDF URL.
"""

import csv
import json
import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote
from xml.etree import ElementTree

import bibtexparser
import requests
from habanero import Crossref
from pymed import PubMed


APP_EMAIL = "anselmo.janio@gmail.com"
CORE_API_KEY = os.getenv("CORE_API_KEY", "")
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")
LANG_FILE = os.path.join(os.path.dirname(__file__), "idioma.json")
DEFAULT_LIMIT = 20


def load_translations(path: str) -> dict:
    """Load translations JSON and return a dictionary."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        messagebox.showerror("Error", f"Failed to load translations: {exc}")
        return {"pt": {}, "en": {}}


def first(value, default=""):
    """Return the first useful value from API fields that may be lists."""
    if isinstance(value, list):
        return value[0] if value else default
    return value or default


def clean_doi(doi: str) -> str:
    """Normalize DOI values for export and PDF lookup."""
    value = str(doi or "").strip()
    if not value:
        return ""
    parts = value.split()
    if not parts:
        return ""
    return parts[0].removeprefix("https://doi.org/")


def safe_year(value):
    """Convert a year-like value to int when possible."""
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


class ArticleSearcherApp:
    """Main application class."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SearchArticle")
        self.trans = load_translations(LANG_FILE)
        self.lang = "pt"
        self.results = []
        self._rebuild_ui()

    def _tr(self, key: str) -> str:
        return self.trans.get(self.lang, {}).get(key, key)

    def _rebuild_ui(self):
        for child in self.root.winfo_children():
            child.destroy()
        self._build_menu()
        self._build_filters()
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

    def _set_lang(self, lang_code: str):
        self.lang = lang_code
        self._rebuild_ui()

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
        ttk.Button(actions, text=self._tr("btn_search"), command=self.run_search).pack(
            side="left"
        )
        ttk.Button(
            actions,
            text=self._tr("download_pdf"),
            command=self.download_selected_pdf,
        ).pack(side="left", padx=8)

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

    def sort_by(self, col: str, descending: bool):
        data = [(self.table.set(k, col), k) for k in self.table.get_children("")]
        data.sort(reverse=descending)
        for idx, (_, key) in enumerate(data):
            self.table.move(key, "", idx)
        self.table.heading(col, command=lambda: self.sort_by(col, not descending))

    def run_search(self):
        self.results.clear()
        self.table.delete(*self.table.get_children())

        query = self.entry_keyword.get().strip()
        year_from = self.entry_year_from.get().strip() or None
        year_to = self.entry_year_to.get().strip() or None
        author_filter = self.entry_author.get().strip().lower()

        if not query:
            messagebox.showwarning(self._tr("warning"), self._tr("missing_query"))
            return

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

        for key, func in searches.items():
            if self.src_vars[key].get():
                try:
                    data = func(query, year_from, year_to)
                except Exception as exc:
                    print(f"Erro inesperado em {key}: {exc}")
                    data = []
                self._append_results(data, author_filter)

        self.results = self._dedupe_results(self.results)
        self._enrich_pdf_urls()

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
            self._console_bibtex(item)

    def _append_results(self, data: list, author_filter: str):
        for article in data:
            if author_filter and author_filter not in article["author"].lower():
                continue
            self.results.append(article)

    def _dedupe_results(self, data: list) -> list:
        seen = set()
        unique = []
        for article in data:
            doi = clean_doi(article.get("doi"))
            key = doi.lower() if doi else re.sub(r"\W+", "", article.get("title", "").lower())
            if not key or key in seen:
                continue
            seen.add(key)
            unique.append(article)
        return unique

    def _enrich_pdf_urls(self):
        for article in self.results:
            if article.get("pdf_url"):
                continue
            doi = clean_doi(article.get("doi"))
            if doi:
                article["pdf_url"] = self.resolve_unpaywall_pdf(doi)

    def _console_bibtex(self, item: dict):
        key = self.generate_bib_key(item)
        print(f"@article{{{key},")
        print(f"  author = {{{item['author']}}},")
        print(f"  title  = {{{item['title']}}},")
        print(f"  year   = {{{item['year']}}},")
        print(f"  doi    = {{{clean_doi(item['doi'])}}},")
        print(f"  url    = {{{item['url']}}},")
        if item.get("pdf_url"):
            print(f"  file   = {{{item['pdf_url']}}},")
        print("}\n")

    @staticmethod
    def generate_bib_key(entry: dict) -> str:
        author_field = entry.get("author", "")
        last_author = (
            author_field.split(",")[0].split()[-1] if author_field else "Author"
        )
        year = entry.get("year") or ""
        title_field = entry.get("title") or ""
        first_word = title_field.split()[0] if title_field.split() else "Untitled"
        return re.sub(r"\W+", "", f"{last_author}{year}{first_word}")

    def export_csv(self):
        if not self.results:
            messagebox.showwarning(self._tr("warning"), self._tr("no_data"))
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv")
        if path:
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
                "ID": self.generate_bib_key(item),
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

    def download_selected_pdf(self):
        selected = self.table.selection()
        if not selected:
            messagebox.showwarning(self._tr("warning"), self._tr("select_article"))
            return
        article = self.results[int(selected[0])]
        pdf_url = article.get("pdf_url")
        if not pdf_url:
            messagebox.showwarning(self._tr("warning"), self._tr("pdf_unavailable"))
            return
        default_name = self._safe_pdf_filename(article)
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF", "*.pdf"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            response = requests.get(pdf_url, timeout=60, stream=True)
            response.raise_for_status()
            with open(path, "wb") as pdf_file:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        pdf_file.write(chunk)
        except Exception as exc:
            messagebox.showerror(self._tr("warning"), f"{self._tr('pdf_error')}: {exc}")
            return
        messagebox.showinfo(self._tr("success"), self._tr("pdf_saved"))

    @staticmethod
    def _safe_pdf_filename(article: dict) -> str:
        title = re.sub(r"[^\w\s.-]", "", article.get("title", "")).strip()
        title = re.sub(r"\s+", "_", title)[:90] or "article"
        return f"{title}.pdf"

    def search_crossref(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no Crossref...")
        cr = Crossref(timeout=60, mailto=APP_EMAIL)
        filters = {}
        if year_from:
            filters["from-pub-date"] = f"{year_from}-01-01"
        if year_to:
            filters["until-pub-date"] = f"{year_to}-12-31"
        try:
            resp = cr.works(query=query, filter=filters, limit=DEFAULT_LIMIT)
        except Exception as exc:
            print(f"Erro na Crossref: {exc}")
            return []
        items = resp["message"]["items"]
        print(f"Crossref: {len(items)} artigos encontrados.")
        out = []
        for item in items:
            year = self._crossref_year(item)
            pdf_url = self._crossref_pdf_url(item)
            out.append(
                self._article(
                    title=first(item.get("title")),
                    author=", ".join(a.get("family", "") for a in item.get("author", [])),
                    doi=item.get("DOI", ""),
                    year=year,
                    url=item.get("URL", ""),
                    source="Crossref",
                    pdf_url=pdf_url,
                )
            )
        return out

    def search_pubmed(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no PubMed...")
        pubmed = PubMed(tool="SearchArticle", email=APP_EMAIL)
        out = []
        try:
            articles = pubmed.query(query, max_results=DEFAULT_LIMIT)
            for article in articles:
                year = article.publication_date.year if article.publication_date else None
                if not self._year_matches(year, year_from, year_to):
                    continue
                authors = ", ".join(
                    f"{a['lastname']} {a.get('firstname', '')}"
                    if isinstance(a, dict)
                    else str(a)
                    for a in article.authors
                )
                pubmed_id = article.pubmed_id.split()[0] if article.pubmed_id else ""
                out.append(
                    self._article(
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
        except Exception as exc:
            print(f"Erro no PubMed: {exc}")
            return []
        print(f"PubMed: {len(out)} artigos encontrados.")
        return out

    def search_semantic(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no Semantic Scholar...")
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
            resp = requests.get(url, params=params, headers=headers, timeout=30)
            if resp.status_code == 429:
                print(
                    "Semantic Scholar atingiu limite de taxa (HTTP 429). "
                    "Tente novamente depois ou configure SEMANTIC_SCHOLAR_API_KEY."
                )
                return []
            resp.raise_for_status()
            data = resp.json().get("data", [])
        except Exception as exc:
            print(f"Erro no Semantic Scholar: {exc}")
            return []
        out = []
        for paper in data:
            year = paper.get("year")
            if not self._year_matches(year, year_from, year_to):
                continue
            pdf = paper.get("openAccessPdf") or {}
            out.append(
                self._article(
                    title=paper.get("title", ""),
                    author=", ".join(a.get("name", "") for a in paper.get("authors", [])),
                    doi=paper.get("externalIds", {}).get("DOI", ""),
                    year=year,
                    url=paper.get("url", ""),
                    source="Semantic Scholar",
                    pdf_url=pdf.get("url", ""),
                )
            )
        print(f"Semantic Scholar: {len(out)} artigos encontrados.")
        return out

    def search_arxiv(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no arXiv...")
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": DEFAULT_LIMIT,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        try:
            resp = requests.get("https://export.arxiv.org/api/query", params=params, timeout=30)
            resp.raise_for_status()
            root = ElementTree.fromstring(resp.content)
        except Exception as exc:
            print(f"Erro no arXiv: {exc}")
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
            if not self._year_matches(published, year_from, year_to):
                continue
            article_url = item.find("atom:id", ns).text
            pdf_url = article_url.replace("/abs/", "/pdf/") + ".pdf"
            entries.append(
                self._article(
                    title=title,
                    author=", ".join(authors),
                    year=published,
                    url=article_url,
                    source="arXiv",
                    pdf_url=pdf_url,
                )
            )
        print(f"arXiv: {len(entries)} artigos encontrados.")
        return entries

    def search_openalex(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no OpenAlex...")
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
            resp = requests.get("https://api.openalex.org/works", params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json().get("results", [])
        except Exception as exc:
            print(f"Erro no OpenAlex: {exc}")
            return []
        out = []
        for work in data:
            best_oa = work.get("best_oa_location") or {}
            authors = ", ".join(
                item.get("author", {}).get("display_name", "")
                for item in work.get("authorships", [])
            )
            out.append(
                self._article(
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
        print(f"OpenAlex: {len(out)} artigos encontrados.")
        return out

    def search_europepmc(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no Europe PMC...")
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
            resp = requests.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json().get("resultList", {}).get("result", [])
        except Exception as exc:
            print(f"Erro no Europe PMC: {exc}")
            return []
        out = []
        for item in data:
            links = item.get("fullTextUrlList", {}).get("fullTextUrl", [])
            pdf_url = self._first_pdf_link(links)
            pmcid = item.get("pmcid", "")
            article_url = (
                f"https://europepmc.org/article/PMC/{pmcid.removeprefix('PMC')}"
                if pmcid
                else item.get("doi", "")
            )
            out.append(
                self._article(
                    title=item.get("title", ""),
                    author=item.get("authorString", ""),
                    doi=item.get("doi", ""),
                    year=item.get("pubYear", ""),
                    url=article_url,
                    source="Europe PMC",
                    pdf_url=pdf_url,
                )
            )
        print(f"Europe PMC: {len(out)} artigos encontrados.")
        return out

    def search_core(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no CORE...")
        if not CORE_API_KEY:
            print("CORE ignorado: defina a variável de ambiente CORE_API_KEY.")
            return []
        url = f"https://api.core.ac.uk/v3/search/works"
        payload = {
            "q": query,
            "limit": DEFAULT_LIMIT,
            "offset": 0,
        }
        headers = {"Authorization": f"Bearer {CORE_API_KEY}"}
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json().get("results", [])
        except Exception as exc:
            print(f"Erro no CORE: {exc}")
            return []
        out = []
        for item in data:
            year = safe_year(item.get("yearPublished") or item.get("publishedDate", "")[:4])
            if not self._year_matches(year, year_from, year_to):
                continue
            download_url = item.get("downloadUrl") or item.get("fullTextLink", "")
            out.append(
                self._article(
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
        print(f"CORE: {len(out)} artigos encontrados.")
        return out

    def search_doaj(self, query, year_from=None, year_to=None) -> list:
        print("\nBuscando no DOAJ...")
        url = f"https://doaj.org/api/search/articles/{quote(query)}"
        params = {"pageSize": DEFAULT_LIMIT}
        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json().get("results", [])
        except Exception as exc:
            print(f"Erro no DOAJ: {exc}")
            return []
        out = []
        for record in data:
            bibjson = record.get("bibjson", {})
            year = safe_year(bibjson.get("year"))
            if not self._year_matches(year, year_from, year_to):
                continue
            links = bibjson.get("link", [])
            pdf_url = self._first_pdf_link(links)
            article_url = first([link.get("url") for link in links if link.get("url")])
            out.append(
                self._article(
                    title=bibjson.get("title", ""),
                    author=", ".join(a.get("name", "") for a in bibjson.get("author", [])),
                    doi=self._identifier_value(bibjson.get("identifier", []), "doi"),
                    year=year,
                    url=article_url,
                    source="DOAJ",
                    pdf_url=pdf_url,
                )
            )
        print(f"DOAJ: {len(out)} artigos encontrados.")
        return out

    def resolve_unpaywall_pdf(self, doi: str) -> str:
        try:
            resp = requests.get(
                f"https://api.unpaywall.org/v2/{doi}",
                params={"email": APP_EMAIL},
                timeout=20,
            )
            if resp.status_code == 404:
                return ""
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            return ""
        best = data.get("best_oa_location") or {}
        return best.get("url_for_pdf") or ""

    @staticmethod
    def _article(
        title="",
        author="",
        doi="",
        year="",
        url="",
        source="",
        pdf_url="",
    ) -> dict:
        return {
            "title": title or "",
            "author": author or "",
            "doi": clean_doi(doi),
            "year": year or "",
            "url": url or "",
            "source": source,
            "pdf_url": pdf_url or "",
        }

    @staticmethod
    def _year_matches(year, year_from=None, year_to=None) -> bool:
        parsed = safe_year(year)
        if year_from and parsed and parsed < int(year_from):
            return False
        if year_to and parsed and parsed > int(year_to):
            return False
        return True

    @staticmethod
    def _crossref_year(item: dict):
        for key in ("published-print", "published-online", "published"):
            parts = item.get(key, {}).get("date-parts", [[None]])
            if parts and parts[0]:
                return parts[0][0]
        return ""

    @staticmethod
    def _crossref_pdf_url(item: dict) -> str:
        for link in item.get("link", []):
            content_type = (link.get("content-type") or "").lower()
            url = link.get("URL", "")
            if "pdf" in content_type or url.lower().endswith(".pdf"):
                return url
        return ""

    @staticmethod
    def _first_pdf_link(links: list) -> str:
        for link in links:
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

    @staticmethod
    def _identifier_value(identifiers: list, identifier_type: str) -> str:
        for identifier in identifiers:
            if identifier.get("type", "").lower() == identifier_type:
                return identifier.get("id", "")
        return ""


def main():
    root = tk.Tk()
    ArticleSearcherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
