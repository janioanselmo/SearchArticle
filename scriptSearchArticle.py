import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from habanero import Crossref
from pymed import PubMed
import requests
import bibtexparser
import csv

APP_EMAIL = "anselmo.janio@gmail.com"

def search_crossref(query, year_from=None, year_to=None):
    """
    Busca artigos na base Crossref usando a API Habanero.

    Args:
        query (str): Termo de busca.
        year_from (str, optional): Ano inicial da busca.
        year_to (str, optional): Ano final da busca.

    Returns:
        list: Lista de dicionários contendo título, autor, DOI, ano, URL e tipo da fonte.
    """
    cr = Crossref(timeout=60)
    filters = {}
    if year_from:
        filters['from-pub-date'] = f"{year_from}-01-01"
    if year_to:
        filters['until-pub-date'] = f"{year_to}-12-31"

    try:
        res = cr.works(query=query, filter=filters, limit=20)
    except Exception as e:
        messagebox.showerror("Erro Crossref", f"[Crossref] Erro na busca: {e}")
        return []

    results = []
    for item in res['message']['items']:
        results.append({
            "title": item.get("title", [""])[0],
            "author": ', '.join([a.get("family", "") for a in item.get("author", [])]) if "author" in item else "",
            "doi": item.get("DOI", ""),
            "year": item.get("published-print", {}).get("date-parts", [[None]])[0][0],
            "url": item.get("URL", ""),
            "type": "crossref"
        })
    return results

def search_semantic(query, year_from=None, year_to=None):
    """
    Busca artigos na base Semantic Scholar via API pública.

    Args:
        query (str): Termo de busca.
        year_from (str, optional): Ano inicial da busca.
        year_to (str, optional): Ano final da busca.

    Returns:
        list: Lista de dicionários contendo título, autor, DOI, ano, URL e tipo da fonte.
    """
    headers = {"Accept": "application/json"}
    url = f"https://api.semanticscholar.org/graph/v1/paper/search?query={query}&limit=20&fields=title,authors,year,url,externalIds"
    response = requests.get(url, headers=headers)
    data = response.json()
    results = []
    for paper in data.get("data", []):
        year = paper.get("year")
        if (year_from and year and year < int(year_from)) or (year_to and year and year > int(year_to)):
            continue
        results.append({
            "title": paper.get("title", ""),
            "author": ', '.join([a.get("name", "") for a in paper.get("authors", [])]),
            "doi": paper.get("externalIds", {}).get("DOI", ""),
            "year": paper.get("year", ""),
            "url": paper.get("url", ""),
            "type": "semantic"
        })
    return results

def search_pubmed(query, year_from=None, year_to=None):
    """
    Realiza busca na base PubMed usando pymed.

    Args:
        query (str): Termo de busca.
        year_from (str, optional): Ano inicial (opcional).
        year_to (str, optional): Ano final (opcional).

    Returns:
        list: Lista de dicionários com: title, author, doi, year, url, type
    """
    pubmed = PubMed(tool="PubMedSearcher", email=APP_EMAIL)
    query_string = query

    results = []
    for article in pubmed.query(query_string, max_results=20):
        year = None
        if article.publication_date:
            year = article.publication_date.year
            if year_from and year < int(year_from):
                continue
            if year_to and year > int(year_to):
                continue

        authors = ', '.join(
            a['lastname'] + ' ' + a.get('firstname', '') if isinstance(a, dict) else str(a)
            for a in article.authors
        ) if article.authors else ''

        results.append({
            "title": article.title or "",
            "author": authors,
            "doi": article.doi or "",
            "year": year,
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{article.pubmed_id.split()[0]}/" if article.pubmed_id else "",
            "type": "pubmed"
        })

    return results

def gerar_chave_bibtex(entry):
    """
    Gera uma chave única para entrada BibTeX com base no autor, ano e primeira palavra do título.

    Args:
        entry (dict): Dicionário representando um artigo.

    Returns:
        str: Chave formatada no estilo BibTeX.
    """
    autor = entry['author'].split(",")[0].split(" ")[-1]
    ano = entry['year']
    palavra = entry['title'].split()[0]
    return f"{autor}{ano}{palavra}"

def export_bibtex_formatado():
    """
    Exporta os resultados da busca no formato BibTeX (.bib) e também imprime no console.
    """
    if not results:
        messagebox.showwarning("Aviso", "Nenhum resultado para exportar.")
        return

    filepath = filedialog.asksaveasfilename(defaultextension=".bib")
    if not filepath:
        return

    entries = []
    for item in results:
        chave = gerar_chave_bibtex(item)
        print(f"@article{{{chave},")
        print(f"  author = {{{item['author']}}},")
        print(f"  title = {{{item['title']}}},")
        print(f"  year = {{{item['year']}}},")
        print(f"  doi = {{{item['doi']}}},")
        print(f"  url = {{{item['url']}}}")
        print("}")

        entry = {
            "ENTRYTYPE": "article",
            "ID": chave,
            "author": item["author"],
            "title": item["title"],
            "year": str(item["year"]),
            "doi": item["doi"],
            "url": item["url"]
        }
        entries.append(entry)

    db = bibtexparser.bibdatabase.BibDatabase()
    db.entries = entries
    with open(filepath, "w", encoding="utf-8") as bibfile:
        bibfile.write(bibtexparser.dumps(db))

    messagebox.showinfo("Sucesso", "Arquivo BibTeX exportado com sucesso.")

def export_csv():
    """
    Exporta os resultados da busca para um arquivo CSV.
    """
    if not results:
        messagebox.showwarning("Aviso", "Nenhum resultado para exportar.")
        return
    filepath = filedialog.asksaveasfilename(defaultextension=".csv")
    if filepath:
        with open(filepath, mode="w", newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
        messagebox.showinfo("Sucesso", "Arquivo CSV exportado com sucesso.")

def run_search():
    """
    Executa as buscas nas bases Crossref, Semantic Scholar e PubMed
    com os parâmetros informados pelo usuário. Atualiza os resultados
    e popula a tabela na interface gráfica.
    """
    global results
    query = entry_query.get()
    year_from = entry_year_from.get()
    year_to = entry_year_to.get()
    results.clear()
    table.delete(*table.get_children())

    data = search_crossref(query, year_from, year_to)
    data += search_semantic(query, year_from, year_to)
    data += search_pubmed(query, year_from, year_to)
    results = data

    for item in results:
        table.insert("", tk.END, values=(item["title"], item["author"], item["year"], item["type"]))

def sort_by_column(col, descending):
    """
    Realiza a ordenação dos dados da tabela pelo nome da coluna.

    Args:
        col (str): Nome da coluna para ordenar.
        descending (bool): Ordenação descendente se True.
    """
    data = [(table.set(child, col), child) for child in table.get_children("")]
    data.sort(reverse=descending)
    for idx, item in enumerate(data):
        table.move(item[1], "", idx)
    table.heading(col, command=lambda: sort_by_column(col, not descending))

# Interface
root = tk.Tk()
root.title("Busca de Artigos Científicos - Eletroporação")
results = []

# Menu
menubar = tk.Menu(root)
file_menu = tk.Menu(menubar, tearoff=0)
file_menu.add_command(label="Exportar CSV", command=export_csv)
file_menu.add_command(label="Exportar BibTeX", command=export_bibtex_formatado)
file_menu.add_separator()
file_menu.add_command(label="Sair", command=root.quit)
menubar.add_cascade(label="Arquivo", menu=file_menu)
root.config(menu=menubar)

# Formulário
frame = ttk.Frame(root, padding=10)
frame.pack(fill="x")

ttk.Label(frame, text="Palavra-chave:").grid(row=0, column=0, sticky="w")
entry_query = ttk.Entry(frame, width=60)
entry_query.grid(row=0, column=1, columnspan=3, sticky="w")

ttk.Label(frame, text="Ano (De):").grid(row=1, column=0, sticky="w")
entry_year_from = ttk.Entry(frame, width=10)
entry_year_from.grid(row=1, column=1, sticky="w")

ttk.Label(frame, text="Ano (Até):").grid(row=1, column=2, sticky="w")
entry_year_to = ttk.Entry(frame, width=10)
entry_year_to.grid(row=1, column=3, sticky="w")

ttk.Button(frame, text="Buscar Artigos", command=run_search).grid(row=2, column=0, columnspan=2, pady=10, sticky="w")

# Tabela
columns = ("Título", "Autor(es)", "Ano", "Fonte")
table = ttk.Treeview(root, columns=columns, show="headings", height=15)
for col in columns:
    table.heading(col, text=col, command=lambda c=col: sort_by_column(c, False))
    table.column(col, width=200)
table.pack(fill="both", expand=True)

root.mainloop()
