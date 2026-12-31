# SearchArticle

Aplicativo desktop em Python (Tkinter) para buscar artigos científicos em múltiplas bases abertas, exportar resultados em CSV/BibTeX e baixar PDFs open access quando uma fonte disponibiliza link permitido.

> Histórico de versões: [`CHANGELOG.md`](./CHANGELOG.md)
> Release history: [`CHANGELOG.md`](./CHANGELOG.md)

---

## 🇧🇷 PT-BR

### Visão geral

Interface gráfica em `tkinter` para pesquisar artigos por palavra-chave, intervalo de anos e autor. Resultados de diferentes fontes são centralizados, deduplicados por DOI (ou por título, ano e autor, quando um dos registros não tem DOI ou é preprint) e enriquecidos com PDFs open access via Unpaywall quando há DOI. As buscas rodam em uma thread separada para que a UI continue responsiva.

### Funcionalidades

- Busca em **OpenAlex, Semantic Scholar, Europe PMC, Crossref, PubMed, arXiv, DOAJ** e **CORE**.
- No arXiv, o resultado traz todas as palavras digitadas; palavras como "of" e "on" são ignoradas. Use aspas para uma frase exata. Com `AND`, `OR` ou `NOT` em maiúsculas, a busca vai como foi digitada.
- Resolução adicional de PDF open access via **Unpaywall** quando há DOI.
- Download de PDF open access selecionado. O arquivo só é gravado se o conteúdo for mesmo um PDF completo.
- Interface multilíngue PT/EN via `idioma.json`.
- Filtros por palavra-chave, ano inicial, ano final e autor. O intervalo de anos vai na consulta de cada base (na CORE, o filtro é feito sobre até 100 registros recebidos). O autor também vai na consulta, menos na CORE e na Semantic Scholar, onde é filtrado sobre até 100 registros; acentos não fazem diferença.
- Fontes que não responderam aparecem no rodapé como **BUSCA INCOMPLETA**, com o motivo; limite de uso (HTTP 429) é tentado de novo antes. Uma base que não termina em 90 segundos é deixada de lado, com o aviso "tempo esgotado".
- Tabela ordenável; a exportação sai na ordem da tela.
- Exportação `.csv` (UTF-8 com BOM, para o Excel mostrar os acentos) e `.bib` (BibTeX), com autores separados por ` and `, chaves sem repetição (`Silva2020Deep`, `Silva2020Deepa`) e caracteres especiais do LaTeX escapados.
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

A chave é opcional. Sem ela, a CORE aceita poucas buscas seguidas; ao passar do limite, o rodapé avisa.

### Semantic Scholar API

```powershell
$env:SEMANTIC_SCHOLAR_API_KEY="sua_chave_semantic_scholar"
python searchArticle.py
```

Reduz erros HTTP `429` por limite de taxa.

### Seu e-mail (opcional)

```powershell
$env:SEARCH_ARTICLE_EMAIL="seu_email"
python searchArticle.py
```

O Unpaywall, que acha a versão aberta dos artigos, só responde com um e-mail. Sem ele a busca funciona, mas esses PDFs não são procurados, e o rodapé avisa. OpenAlex, Crossref e PubMed também o recebem, quando definido.

### Fontes acadêmicas

| Fonte | Uso |
|---|---|
| OpenAlex | Descoberta ampla, metadados, DOI e links open access |
| Semantic Scholar | Relevância, autores, DOI e `openAccessPdf` |
| Europe PMC | Literatura biomédica, texto completo, PDF open access |
| CORE | Repositórios open access (chave de API opcional) |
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

Os testes em `tests/test_helpers.py` cobrem os parsers puros e os helpers de dedupe/normalização; `tests/test_search_app.py` cobre busca, exportação, download e troca de idioma com respostas simuladas, sem acesso à rede.

### Observações técnicas

- O programa não envia e-mail nenhum às bases, a não ser que você defina `SEARCH_ARTICLE_EMAIL`. O `User-Agent` é `SearchArticle/<versão>`, com `(mailto:...)` quando há e-mail.
- Buscas dependem de APIs públicas e podem falhar por limite de taxa, indisponibilidade ou ausência de internet. Todas as falhas são logadas e mostradas no rodapé; a busca segue com as fontes que responderam.
- Registros sem DOI são aceitos, mas a resolução via Unpaywall só funciona com DOI.
- Logs ficam em `search_article.log` ao lado do script, com até 1 MB e três arquivos anteriores (`.1` a `.3`). Em pasta sem permissão de escrita, o programa abre sem gravar o log.
- O HTTPS é conferido com os certificados do sistema operacional (`truststore`); assim as buscas funcionam também com antivírus que inspeciona o tráfego.
- Python 3.10+.

### Licença

Distribuído sob **MIT**. Veja [`LICENSE`](./LICENSE).

---

## 🇺🇸 English

### Overview

Tkinter GUI to search scientific articles by keyword, year range and author. Results from several sources are centralized, deduplicated by DOI (or by title, year and author, when one of the records has no DOI or is a preprint) and enriched with open-access PDFs via Unpaywall when a DOI is present. Search and download run on a worker thread so the UI stays responsive.

### Features

- Search in **OpenAlex, Semantic Scholar, Europe PMC, Crossref, PubMed, arXiv, DOAJ** and **CORE**.
- In arXiv, results have every word typed; words such as "of" and "on" are ignored. Use quotes for an exact phrase. With `AND`, `OR` or `NOT` in capitals, the search goes as typed.
- Open-access PDF resolution via **Unpaywall** when a DOI is available.
- PDF download for the selected article. The file is only saved when the content is a complete PDF.
- Multilingual UI (PT/EN) via `idioma.json`.
- Filters by keyword, start year, end year and author. The year range is sent in each source's query (for CORE, up to 100 received records are filtered locally). The author is sent too, except to CORE and Semantic Scholar, where up to 100 records are filtered locally; accents make no difference.
- Sources that did not answer are shown in the footer as **INCOMPLETE SEARCH**, with the reason; rate limits (HTTP 429) are retried first. A source that does not finish in 90 seconds is left out, shown as "timed out".
- Sortable results table; exports follow the order on screen.
- CSV (UTF-8 with BOM, so Excel shows accents) and BibTeX export, with authors joined by ` and `, unique keys (`Silva2020Deep`, `Silva2020Deepa`) and LaTeX special characters escaped.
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

The key is optional. Without it CORE accepts only a few searches in a row; past the limit, the status bar says so.

### Semantic Scholar API

```powershell
$env:SEMANTIC_SCHOLAR_API_KEY="your_semantic_scholar_key"
python searchArticle.py
```

Reduces HTTP `429` rate-limit errors.

### Your email (optional)

```powershell
$env:SEARCH_ARTICLE_EMAIL="your_email"
python searchArticle.py
```

Unpaywall, which finds the open version of the articles, only answers with an email. Without it the search works, but those PDFs are not looked up, and the status bar says so. OpenAlex, Crossref and PubMed also receive it when set.

### Academic sources

| Source | Use |
|---|---|
| OpenAlex | Broad discovery, metadata, DOI and open access links |
| Semantic Scholar | Relevance, authors, DOI and `openAccessPdf` |
| Europe PMC | Biomedical literature, full text and open-access PDF |
| CORE | Open-access repositories (API key optional) |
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

Tests in `tests/test_helpers.py` cover the pure parsers and the dedupe/normalization helpers; `tests/test_search_app.py` covers search, export, download and language change with simulated answers, without network access.

### Technical notes

- The app sends no email to the sources unless you set `SEARCH_ARTICLE_EMAIL`. `User-Agent` is `SearchArticle/<version>`, plus `(mailto:...)` when there is an email.
- Searches depend on public APIs and may fail due to rate limits, downtime or lack of internet. All failures are logged and shown in the footer; the search continues with whichever sources answered.
- Records without a DOI are accepted, but Unpaywall resolution only works when there is a DOI.
- Logs are written to `search_article.log` next to the script, up to 1 MB plus three older files (`.1` to `.3`). In a read-only folder the app opens without a log file.
- HTTPS is checked with the operating system certificates (`truststore`), so searches also work behind an antivirus that inspects the traffic.
- Python 3.10+.

### License

Distributed under **MIT**. See [`LICENSE`](./LICENSE).
