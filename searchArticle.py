#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Multi-source Scientific Article Search App
Supports Crossref, PubMed, Semantic Scholar, arXiv, IEEE & Scopus (placeholders)
Dynamic multilingual UI via JSON (pt / en)
Export to CSV & BibTeX, console BibTeX output
PEP8 + Google-style docstrings
"""

import os
import json
import csv
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import requests
from habanero import Crossref
from pymed import PubMed
import bibtexparser
import time
from xml.etree import ElementTree

# Path to language file (must exist as idioma.json alongside this script)
LANG_FILE = os.path.join(os.path.dirname(__file__), 'idioma.json')


def load_translations(path: str) -> dict:
    """Load translations JSON and return as dict."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        messagebox.showerror("Error", f"Failed to load translations: {e}")
        return {"pt": {}, "en": {}}


class ArticleSearcherApp:
    """Main application class."""

    def __init__(self, root: tk.Tk):
        """
        Initialize UI, translations, and variables.

        Args:
            root: Main Tkinter window.
        """
        self.root = root
        self.root.title("Article Search App")
        self.trans = load_translations(LANG_FILE)
        self.lang = 'pt'
        self.results = []
        self._rebuild_ui()

    def _tr(self, key: str) -> str:
        """
        Translate a key for current language.

        Args:
            key: translation key

        Returns:
            Translated string or key if missing.
        """
        return self.trans.get(self.lang, {}).get(key, key)

    def _rebuild_ui(self):
        """Destroy and rebuild all UI components (menu, filters, table)."""
        # Clear existing
        for child in self.root.winfo_children():
            child.destroy()
        # Build fresh
        self._build_menu()
        self._build_filters()
        self._build_table()

    def _build_menu(self):
        """Create the top menu bar (File, Language)."""
        menubar = tk.Menu(self.root)

        # File menu
        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label=self._tr("export_csv"),
                              command=self.export_csv)
        file_menu.add_command(label=self._tr("export_bib"),
                              command=self.export_bibtex)
        file_menu.add_separator()
        file_menu.add_command(label=self._tr("exit"),
                              command=self.root.quit)
        menubar.add_cascade(label=self._tr("menu_file"), menu=file_menu)

        # Language menu
        lang_menu = tk.Menu(menubar, tearoff=False)
        self.lang_var = tk.StringVar(value=self.lang)
        lang_menu.add_radiobutton(label="Português",
                                  variable=self.lang_var,
                                  value='pt',
                                  command=lambda: self._set_lang('pt'))
        lang_menu.add_radiobutton(label="English",
                                  variable=self.lang_var,
                                  value='en',
                                  command=lambda: self._set_lang('en'))
        menubar.add_cascade(label=self._tr("menu_lang"), menu=lang_menu)

        self.root.config(menu=menubar)

    def _set_lang(self, lang_code: str):
        """
        Switch UI language and rebuild interface.

        Args:
            lang_code: 'pt' or 'en'
        """
        self.lang = lang_code
        self._rebuild_ui()

    def _build_filters(self):
        """Create filter frame with input fields and source checkboxes."""
        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill="x")

        # Configure grid weights
        for i in range(4):
            frame.columnconfigure(i, weight=1 if i % 2 == 1 else 0)

        # Keyword
        ttk.Label(frame, text=self._tr("label_keyword")) \
            .grid(row=0, column=0, sticky="w", pady=2)
        self.entry_keyword = ttk.Entry(frame)
        self.entry_keyword.grid(row=0, column=1, columnspan=3,
                                sticky="we", padx=5)

        # Year from/to
        ttk.Label(frame, text=self._tr("label_year_from")) \
            .grid(row=1, column=0, sticky="w", pady=2)
        self.entry_year_from = ttk.Entry(frame, width=10)
        self.entry_year_from.grid(row=1, column=1, sticky="w", padx=5)
        ttk.Label(frame, text=self._tr("label_year_to")) \
            .grid(row=1, column=2, sticky="w", pady=2)
        self.entry_year_to = ttk.Entry(frame, width=10)
        self.entry_year_to.grid(row=1, column=3, sticky="w", padx=5)

        # Author
        ttk.Label(frame, text=self._tr("label_author")) \
            .grid(row=2, column=0, sticky="w", pady=2)
        self.entry_author = ttk.Entry(frame)
        self.entry_author.grid(row=2, column=1, columnspan=3,
                               sticky="we", padx=5)

        # Sources group
        sources_frame = ttk.LabelFrame(
            frame,
            text=self._tr("label_sources"),
            padding=8
        )
        sources_frame.grid(row=3, column=0, columnspan=4,
                           sticky="we", pady=(10, 0))

        sources = ["crossref", "pubmed", "semantic", "arxiv", "ieee",
                   "scopus"]
        self.src_vars = {}
        for idx, src in enumerate(sources):
            var = tk.BooleanVar(value=True)
            cb = ttk.Checkbutton(
                sources_frame,
                text=self._tr(f"src_{src}"),
                variable=var
            )
            r, c = divmod(idx, 3)
            cb.grid(row=r, column=c, sticky="w",
                    padx=5, pady=2)
            self.src_vars[src] = var

        # Search button
        ttk.Button(
            frame,
            text=self._tr("btn_search"),
            command=self.run_search
        ).grid(row=4, column=0, sticky="w", pady=10)

    def _build_table(self):
        """Create the Treeview table for displaying results."""
        cols = ("title", "author", "year", "source")
        self.table = ttk.Treeview(self.root,
                                  columns=cols,
                                  show="headings")
        for col in cols:
            self.table.heading(
                col,
                text=self._tr(f"col_{col}"),
                command=lambda c=col: self.sort_by(c, False)
            )
            self.table.column(col, width=200)
        self.table.pack(fill="both", expand=True)

    def sort_by(self, col: str, descending: bool):
        """
        Sort table by given column.

        Args:
            col: column key
            descending: sort order
        """
        data = [(self.table.set(k, col), k)
                for k in self.table.get_children('')]
        data.sort(reverse=descending)
        for idx, (_, k) in enumerate(data):
            self.table.move(k, '', idx)
        self.table.heading(col,
                           command=lambda: self.sort_by(col,
                                                       not descending))

    def run_search(self):
        """Gather filters, perform searches, populate table and console."""
        self.results.clear()
        self.table.delete(*self.table.get_children())

        query = self.entry_keyword.get().strip()
        year_from = self.entry_year_from.get().strip() or None
        year_to = self.entry_year_to.get().strip() or None
        author_filter = self.entry_author.get().strip().lower()

        if self.src_vars["crossref"].get():
            self._append_results(
                self.search_crossref(query, year_from, year_to),
                author_filter
            )
        if self.src_vars["pubmed"].get():
            self._append_results(
                self.search_pubmed(query, year_from, year_to),
                author_filter
            )
        if self.src_vars["semantic"].get():
            self._append_results(
                self.search_semantic(query, year_from, year_to),
                author_filter
            )
        if self.src_vars["arxiv"].get():
            self._append_results(
                self.search_arxiv(query),
                author_filter
            )
        # placeholders for IEEE & Scopus...

        for item in self.results:
            self.table.insert('', 'end', values=(
                item["title"], item["author"],
                item["year"], item["source"]
            ))
            self._console_bibtex(item)

    def _append_results(self, data: list, author_filter: str):
        """
        Filter by author if needed, extend self.results.

        Args:
            data: list of article dicts
            author_filter: substring to filter authors
        """
        for d in data:
            if author_filter and author_filter not in d["author"].lower():
                continue
            self.results.append(d)

    def _console_bibtex(self, item: dict):
        """
        Print one BibTeX entry to console.

        Args:
            item: article dict
        """
        key = self.generate_bib_key(item)
        print(f"@article{{{key},")
        print(f"  author = {{{item['author']}}},")
        print(f"  title  = {{{item['title']}}},")
        print(f"  year   = {{{item['year']}}},")
        print(f"  doi    = {{{item['doi'].split()[0]}}},")
        print(f"  url    = {{{item['url']}}}")
        print("}\n")

    @staticmethod
    def generate_bib_key(entry: dict) -> str:
        """
        Generate a simple BibTeX key: LastAuthor+Year+FirstTitleWord.

        Args:
            entry: article dict containing 'author', 'year', 'title'.

        Returns:
            A string key.
        """
        author_field = entry.get('author', '')
        last_author = (author_field.split(',')[0].split()[-1]
                       if author_field else 'Author')
        year = entry.get('year') or ''
        title_field = entry.get('title') or ''
        first_word = title_field.split()[0] if title_field.split() else 'Untitled'
        return f"{last_author}{year}{first_word}"

    def export_csv(self):
        """Export current results to CSV."""
        if not self.results:
            messagebox.showwarning(self._tr("warning"),
                                   self._tr("no_data"))
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv")
        if path:
            with open(path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=self.results[0].keys())
                writer.writeheader()
                for row in self.results:
                    r = dict(row)
                    r['doi'] = r['doi'].split()[0]
                    writer.writerow(r)
            messagebox.showinfo(self._tr("success"),
                                self._tr("csv_saved"))

    def export_bibtex(self):
        """Export current results to BibTeX file."""
        if not self.results:
            messagebox.showwarning(self._tr("warning"),
                                   self._tr("no_data"))
            return
        path = filedialog.asksaveasfilename(defaultextension=".bib")
        if not path:
            return
        db = bibtexparser.bibdatabase.BibDatabase()
        db.entries = []
        for item in self.results:
            key = self.generate_bib_key(item)
            db.entries.append({
                "ENTRYTYPE": "article",
                "ID": key,
                "author": item["author"],
                "title": item["title"],
                "year": str(item["year"]),
                "doi": item["doi"].split()[0],
                "url": item["url"]
            })
        with open(path, 'w', encoding='utf-8') as bibfile:
            bibfile.write(bibtexparser.dumps(db))
        messagebox.showinfo(self._tr("success"),
                            self._tr("bib_saved"))

    def search_crossref(self, query, year_from=None, year_to=None) -> list:
        """Search Crossref for articles, with console output."""
        print("\n🔍 Buscando no Crossref...")
        cr = Crossref(timeout=60)
        filters = {}
        if year_from:
            filters['from-pub-date'] = f"{year_from}-01-01"
        if year_to:
            filters['until-pub-date'] = f"{year_to}-12-31"
        try:
            resp = cr.works(query=query, filter=filters, limit=20)
        except Exception as e:
            print(f"❌ Erro na Crossref: {e}")
            return []
        items = resp['message']['items']
        print(f"✅ Crossref: {len(items)} artigos encontrados.")
        out = []
        for i in items:
            out.append({
                "title": i.get("title", [""])[0],
                "author": ', '.join(a.get("family", "") for a in i.get("author", [])),
                "doi": i.get("DOI", ""),
                "year": i.get("published-print", {}).get("date-parts", [[None]])[0][0],
                "url": i.get("URL", ""),
                "source": "Crossref"
            })
        return out

    def search_pubmed(self, query, year_from=None, year_to=None) -> list:
        """Search PubMed via pymed, with console output."""
        print("\n🔍 Buscando no PubMed...")
        pm = PubMed(tool="PMApp", email="you@example.com")
        out = []
        count = 0
        for art in pm.query(query, max_results=20):
            yr = None
            if art.publication_date:
                yr = art.publication_date.year
                if year_from and yr < int(year_from):
                    continue
                if year_to and yr > int(year_to):
                    continue
            authors = ', '.join(
                f"{a['lastname']} {a.get('firstname', '')}"
                if isinstance(a, dict) else str(a)
                for a in art.authors
            )
            out.append({
                "title": art.title or "",
                "author": authors,
                "doi": art.doi or "",
                "year": yr,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{art.pubmed_id.split()[0]}/"
                if art.pubmed_id else "",
                "source": "PubMed"
            })
            count += 1
        print(f"✅ PubMed: {count} artigos encontrados.")
        return out

    def search_semantic(self, query, year_from=None, year_to=None) -> list:
        """Search Semantic Scholar via public API, with console output."""
        print("\n🔍 Buscando no Semantic Scholar...")
        url = "https://api.semanticscholar.org/graph/v1/paper/search"
        params = {"query": query, "limit": 20,
                  "fields": "title,authors,year,url,externalIds"}
        try:
            resp = requests.get(url, params=params, timeout=30).json()
        except Exception as e:
            print(f"❌ Erro no Semantic Scholar: {e}")
            return []
        data = resp.get("data", [])
        print(f"✅ Semantic Scholar: {len(data)} artigos encontrados.")
        out = []
        for p in data:
            yr = p.get("year")
            if year_from and yr and yr < int(year_from):
                continue
            if year_to and yr and yr > int(year_to):
                continue
            out.append({
                "title": p.get("title", ""),
                "author": ', '.join(a.get("name", "") for a in p.get("authors", [])),
                "doi": p.get("externalIds", {}).get("DOI", ""),
                "year": yr,
                "url": p.get("url", ""),
                "source": "Semantic Scholar"
            })
        return out

    def search_arxiv(self, query, max_results=20) -> list:
        """Search arXiv for articles matching `query`, with console output."""
        print("\n🔍 Buscando no arXiv...")
        base_url = "http://export.arxiv.org/api/query"
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": max_results,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        try:
            resp = requests.get(base_url, params=params, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            print(f"❌ Erro no arXiv: {e}")
            return []
        root = ElementTree.fromstring(resp.content)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entries = []
        for e in root.findall("atom:entry", ns):
            title = e.find("atom:title", ns).text.strip().replace("\n", " ")
            authors = [a.find("atom:name", ns).text
                       for a in e.findall("atom:author", ns)]
            published = e.find("atom:published", ns).text[:4]
            link = e.find("atom:id", ns).text
            entries.append({
                "title": title,
                "author": ", ".join(authors),
                "year": published,
                "doi": "",
                "url": link,
                "source": "arXiv"
            })
        print(f"✅ arXiv: {len(entries)} artigos encontrados.")
        return entries


def main():
    """Entry point."""
    root = tk.Tk()
    ArticleSearcherApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
