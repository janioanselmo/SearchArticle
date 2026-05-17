# SearchArticle

Aplicativo desktop em Python (Tkinter) para buscar artigos científicos em múltiplas bases abertas, exportar resultados em CSV/BibTeX e baixar PDFs open access quando uma fonte disponibiliza link permitido.

> Histórico de versões: [`CHANGELOG.md`](./CHANGELOG.md)
> Release history: [`CHANGELOG.md`](./CHANGELOG.md)

---

## 🇧🇷 PT-BR

### Visão geral

Interface gráfica em `tkinter` para pesquisar artigos por palavra-chave, intervalo de anos e autor. Resultados de diferentes fontes são centralizados, deduplicados por DOI/título e enriquecidos com PDFs open access via Unpaywall quando há DOI. As buscas rodam em uma thread separada para que a UI continue responsiva.

### Funcionalidades

- Busca em **OpenAlex, Semantic Scholar, Europe PMC, Crossref, PubMed, arXiv, DOAJ** e (opcional) **CORE**.
- Resolução adicional de PDF open access via **Unpaywall** quando há DOI.
- Download de PDF open access selecionado.
- Interface multilíngue PT/EN via `idioma.json`.
- Filtros por palavra-chave, ano inicial, ano final e autor.
- Tabela ordenável.
- Exportação `.csv` e `.bib` (BibTeX).
- **Busca e download em threads**: barra de progresso indeterminada + status no rodapé; UI nunca congela.
- Logging em `search_article.log` para diagnóstico.

### Estrutura

| Arquivo | Descrição |
|---|---|
| `searchArticle.py` | Aplicação principal (Tk, threading, buscas, exports) |
| `helpers.py` | Funções puras (DOI, ano, dedupe, bibkey, parsers de campo de cada API) — testáveis isoladamente |
| `http_client.py` | Sessão `requests` compartilhada com `User-Agent` identificado |
| `idioma.json` | Textos da interface em PT e EN |
| `requirements.txt` | Dependências Python (versões pinadas) |
| `tests/` | Smoke tests dos helpers via pytest |

### Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Execução

```powershell
python searchArticle.py
```

### CORE API

```powershell
$env:CORE_API_KEY="sua_chave_core"
python searchArticle.py
```

Sem essa variável, a busca CORE inicia desmarcada.

### Semantic Scholar API

```powershell
$env:SEMANTIC_SCHOLAR_API_KEY="sua_chave_semantic_scholar"
python searchArticle.py
```

Reduz erros HTTP `429` por limite de taxa.

### Fontes acadêmicas

| Fonte | Uso |
|---|---|
| OpenAlex | Descoberta ampla, metadados, DOI e links open access |
| Semantic Scholar | Relevância, autores, DOI e `openAccessPdf` |
| Europe PMC | Literatura biomédica, texto completo, PDF open access |
| CORE | Repositórios open access (chave de API necessária) |
| Crossref | Metadados DOI, licenças e links de texto completo |
| PubMed | Metadados biomédicos |
| arXiv | Preprints e PDF direto |
| DOAJ | Periódicos open access |
| Unpaywall | Resolução de PDF open access por DOI |

### Testes

```powershell
pip install pytest
pytest
```

Os testes em `tests/test_helpers.py` cobrem os parsers puros e os helpers de dedupe/normalização (48 testes na release v1.1.0).

### Observações técnicas

- E-mail enviado às APIs e como `User-Agent`: `anselmo.janio@gmail.com`. O `User-Agent` é `SearchArticle/<versão> (mailto:...)`.
- Buscas dependem de APIs públicas e podem falhar por limite de taxa, indisponibilidade ou ausência de internet. Todas as falhas são logadas; a busca segue com as fontes que responderam.
- Registros sem DOI são aceitos, mas a resolução via Unpaywall só funciona com DOI.
- Logs ficam em `search_article.log` ao lado do script.
- Python 3.10+.

### Licença

Distribuído sob **MIT**. Veja [`LICENSE`](./LICENSE).

---

## 🇺🇸 English

### Overview

Tkinter GUI to search scientific articles by keyword, year range and author. Results from several sources are centralized, deduplicated by DOI/title and enriched with open-access PDFs via Unpaywall when a DOI is present. Search and download run on a worker thread so the UI stays responsive.

### Features

- Search in **OpenAlex, Semantic Scholar, Europe PMC, Crossref, PubMed, arXiv, DOAJ** and (optional) **CORE**.
- Open-access PDF resolution via **Unpaywall** when a DOI is available.
- PDF download for the selected article.
- Multilingual UI (PT/EN) via `idioma.json`.
- Filters by keyword, start year, end year and author.
- Sortable results table.
- CSV and BibTeX export.
- **Threaded search and download**: indeterminate progress bar + status in the footer; UI never freezes.
- Logging to `search_article.log` for diagnostics.

### Structure

| File | Description |
|---|---|
| `searchArticle.py` | Main app (Tk, threading, searches, exports) |
| `helpers.py` | Pure helpers (DOI, year, dedupe, bib key, per-API field parsers) — testable in isolation |
| `http_client.py` | Shared `requests` session with an identified `User-Agent` |
| `idioma.json` | UI strings in Portuguese and English |
| `requirements.txt` | Pinned Python dependencies |
| `tests/` | pytest smoke tests for the helpers |

### Installation

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Run

```powershell
python searchArticle.py
```

### CORE API

```powershell
$env:CORE_API_KEY="your_core_key"
python searchArticle.py
```

Without this variable, CORE search starts unchecked.

### Semantic Scholar API

```powershell
$env:SEMANTIC_SCHOLAR_API_KEY="your_semantic_scholar_key"
python searchArticle.py
```

Reduces HTTP `429` rate-limit errors.

### Academic sources

| Source | Use |
|---|---|
| OpenAlex | Broad discovery, metadata, DOI and open access links |
| Semantic Scholar | Relevance, authors, DOI and `openAccessPdf` |
| Europe PMC | Biomedical literature, full text and open-access PDF |
| CORE | Open-access repositories (API key required) |
| Crossref | DOI metadata, licenses and full-text links |
| PubMed | Biomedical metadata |
| arXiv | Preprints and direct PDF |
| DOAJ | Open-access journals |
| Unpaywall | Open-access PDF resolution by DOI |

### Tests

```powershell
pip install pytest
pytest
```

Tests in `tests/test_helpers.py` cover the pure parsers and the dedupe/normalization helpers (48 tests passing on v1.1.0).

### Technical notes

- API email and `User-Agent` value: `anselmo.janio@gmail.com`. `User-Agent` format: `SearchArticle/<version> (mailto:...)`.
- Searches depend on public APIs and may fail due to rate limits, downtime or lack of internet. All failures are logged; the search continues with whichever sources answered.
- Records without a DOI are accepted, but Unpaywall resolution only works when there is a DOI.
- Logs are written to `search_article.log` next to the script.
- Python 3.10+.

### License

Distributed under **MIT**. See [`LICENSE`](./LICENSE).
