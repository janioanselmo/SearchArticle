# Changelog

Histórico de versões do SearchArticle.
SearchArticle release history.

Formato: [Keep a Changelog](https://keepachangelog.com/).

---

## [Unreleased]

### 🇧🇷 PT-BR
- arXiv: a busca exige todas as palavras, em vez de qualquer uma ("magnetic hysteresis": de 200.003 para 2.362 resultados). Palavras como "of" e "on" são ignoradas e frases entre aspas são mantidas.
- Uma base que não responde não trava mais a busca nem o fechamento do programa: cada uma tem no máximo 90 segundos, e a que não termina aparece no rodapé como "tempo esgotado".
- PubMed: títulos com itálico ou subscrito saem inteiros, autores coletivos aparecem e o DOI de uma referência citada não é mais tomado como o do artigo.
- O autor vai na consulta das bases que aceitam, em vez de ser filtrado só entre os primeiros resultados; o filtro ignora acentos ("Miklavcic" encontra "Miklavčič").
- DOAJ: os PDFs abertos informados pela base são reconhecidos.
- PDF cortado é recusado também quando o servidor não informa o tamanho, assim como página HTML que cita um PDF.
- Crossref e PubMed também tentam de novo no limite de uso (HTTP 429). As duas são consultadas direto, sem `habanero` e `pymed`, que saíram do `requirements.txt`. Isso resolve também a falha da Crossref com o `habanero` 1.x.
- Exportar para um arquivo que não pode ser gravado mostra um aviso, e a exportação segue a ordem da tela.
- Títulos sem marcas HTML; o mesmo artigo com e sem DOI, ou como preprint e publicado, aparece uma vez só, com o PDF aberto; página de rede no lugar da resposta do arXiv conta como falha.
- Rodapé quebra a linha quando o aviso é longo, e a tabela tem barra de rolagem.
- Base que falha aparece no rodapé, com o motivo, em vez de parecer "zero resultados".
- CORE funciona sem chave, com limite de uso menor, e já vem marcada.
- HTTPS conferido com os certificados do sistema (`truststore`): antivírus que inspeciona o tráfego não derruba mais as buscas.
- Europe PMC, PubMed e Crossref não mostram mais artigos fora do período pedido.
- O e-mail do autor saiu do código: cada usuário informa o seu em `SEARCH_ARTICLE_EMAIL` (opcional). **Sem ele, o Unpaywall não é consultado.**
- Filtro de ano enviado às bases, consultas em paralelo e BibTeX com autores e chaves válidos.
- BibTeX: `%`, `&`, `_`, `#`, `$` e `^` no título e nos autores saem escapados e não quebram mais a compilação no LaTeX; fórmulas entre `$` são mantidas.
- CSV abre no Excel com os acentos certos (UTF-8 com BOM).
- DOI com endereço antigo (`http://`, `dx.doi.org`) é reconhecido, artigo da Europe PMC sem PMCID ganha link clicável e DOI com símbolos vai codificado ao Unpaywall.
- Log limitado a 1 MB mais três arquivos anteriores; pasta sem permissão de escrita não impede o programa de abrir.

### 🇺🇸 English
- arXiv: the search requires every word instead of any of them ("magnetic hysteresis": from 200,003 to 2,362 results). Words such as "of" and "on" are ignored, and quoted phrases are kept.
- A source that does not answer no longer holds the search or the closing of the app: each one has at most 90 seconds, and one that does not finish is shown as "timed out".
- PubMed: titles with italics or subscripts are whole, group authors are shown, and the DOI of a cited reference is no longer taken as the article's own.
- The author is sent to the sources that accept it, instead of being filtered only among the first results; the filter ignores accents ("Miklavcic" finds "Miklavčič").
- DOAJ: open PDFs given by the source are recognized.
- A truncated PDF is refused also when the server does not state its size, and so is an HTML page that mentions a PDF.
- Crossref and PubMed also retry on a rate limit (HTTP 429). Both are queried directly, without `habanero` and `pymed`, which left `requirements.txt`. This also settles the Crossref failure with `habanero` 1.x.
- Exporting to a file that cannot be written shows a message, and exports follow the order on screen.
- Titles without HTML tags; the same article with and without a DOI, or as preprint and published, is shown once, with the open PDF; a network page in place of the arXiv answer counts as a failure.
- The status bar wraps long messages, and the table has a scroll bar.
- A source that fails is shown in the status bar with the reason, instead of looking like "zero results".
- CORE works without a key, with a lower rate limit, and starts checked.
- HTTPS checked with the system certificates (`truststore`): an antivirus that inspects the traffic no longer breaks the searches.
- Europe PMC, PubMed and Crossref no longer show articles outside the requested period.
- The author's email was removed from the code: each user sets their own in `SEARCH_ARTICLE_EMAIL` (optional). **Without it, Unpaywall is not queried.**
- Year filter sent to the sources, parallel queries, and BibTeX with valid authors and keys.
- BibTeX: `%`, `&`, `_`, `#`, `$` and `^` in titles and authors are escaped and no longer break the LaTeX build; formulas between `$` are kept.
- The CSV opens in Excel with the right accents (UTF-8 with BOM).
- DOIs with an old address (`http://`, `dx.doi.org`) are recognized, Europe PMC articles without a PMCID get a working link, and DOIs with symbols are encoded for Unpaywall.
- Log limited to 1 MB plus three older files; a read-only folder no longer keeps the app from opening.

## [v1.1.0] — 2026-05-17 — Threading, logging, testes e limpeza / Threading, logging, tests and cleanup

### 🇧🇷 PT-BR

#### UI nunca mais congela
- `run_search` agora roda em uma `threading.Thread`. Resultados são aplicados ao `Treeview` no main thread via `root.after`.
- Barra de progresso indeterminada + texto de status no rodapé enquanto a busca está em andamento.
- Botões **Buscar** e **Baixar PDF** desabilitam durante a operação para evitar disparo duplo.
- `_enrich_pdf_urls` (Unpaywall por artigo) também roda na worker thread.
- `download_selected_pdf` movido para uma thread, com status `Baixando PDF…`.

#### HTTP e logs
- Nova `requests.Session` central em `http_client.py` com `User-Agent: SearchArticle/<versão> (mailto:...)`. Antes várias chamadas iam sem identificação — boa prática contra rate limits e necessária pra APIs polidas como OpenAlex.
- `print(...)` substituídos por `logging` (handlers: arquivo `search_article.log` + stderr).
- Builds PyInstaller `--windowed` deixam de perder mensagens — a saída fica registrada em arquivo.

#### Limpeza estrutural
- **Removido `scriptSearchArticle.py`** (versão "legada" do README). Era código morto, dependia de variáveis globais que só existiam após a criação da GUI no fim do arquivo, e tinha `requests.get` sem timeout.
- Novo `helpers.py` com toda a lógica pura (DOI, ano, dedupe, bibkey, parsers de campo de cada API). Sem dependências de rede ou Tk — testável em isolamento.

#### Robustez de parser (descoberto pelos testes)
- **Bug em `crossref_year`**: quando `published-print` não existia mas `published-online` sim, a função retornava `None` em vez do ano correto. O default `[[None]]` era `truthy` e o `parts[0]` (`[None]`) também, então a primeira iteração "casava" e retornava `None`. Corrigido para checar explicitamente `parts[0][0] is not None`.

#### Governança
- Novo `LICENSE` (MIT, Copyright Jânio Anselmo).
- Novo `.gitignore` cobrindo `__pycache__`, `.venv`, IDE, `*.log` e outputs (`*.csv`, `*.bib`, `*.pdf`).
- `requirements.txt` com faixas conservadoras (`>=major.minor,<major+1`) — evita quebra silenciosa em major bump das libs.
- README enxugado; seção "Auditoria / Audit" placeholder removida.
- 48 smoke tests em `tests/test_helpers.py` (todos passando).
- Adicionadas as chaves `status_searching`, `status_downloading`, `status_results` em `idioma.json` (PT + EN).

### 🇺🇸 English

#### UI no longer freezes
- `run_search` runs in a `threading.Thread`. Results are pushed into the `Treeview` on the main thread via `root.after`.
- Indeterminate progress bar + status text in the footer while a search is in flight.
- **Search** and **Download PDF** buttons disable during work to prevent double-click.
- `_enrich_pdf_urls` (per-article Unpaywall) runs in the worker thread.
- `download_selected_pdf` moved to a thread, with status `Downloading PDF…`.

#### HTTP and logging
- New centralized `requests.Session` in `http_client.py` with `User-Agent: SearchArticle/<version> (mailto:...)`. Previously many calls were anonymous — polite identification helps with rate limits and is required by polite APIs like OpenAlex.
- `print(...)` replaced with `logging` (handlers: `search_article.log` file + stderr).
- PyInstaller `--windowed` builds no longer lose messages — output is recorded to the log file.

#### Structural cleanup
- **Removed `scriptSearchArticle.py`** (the README's "legacy" version). It was dead code, depended on global variables that only existed after the GUI was built at the bottom of the file, and contained `requests.get` with no timeout.
- New `helpers.py` containing all pure logic (DOI, year, dedupe, bib key, per-API field parsers). No network or Tk dependency — testable in isolation.

#### Parser robustness (caught by the tests)
- **Bug in `crossref_year`**: when `published-print` was missing but `published-online` was present, the function returned `None` instead of the correct year. The default `[[None]]` is truthy and so is `parts[0]` (`[None]`), so the first iteration "matched" and returned `None`. Fixed to check `parts[0][0] is not None` explicitly.

#### Governance
- New `LICENSE` (MIT, Copyright Jânio Anselmo).
- New `.gitignore` covering `__pycache__`, `.venv`, IDE, `*.log` and outputs (`*.csv`, `*.bib`, `*.pdf`).
- `requirements.txt` pinned with conservative ranges (`>=major.minor,<major+1`) to prevent silent breakage on major upgrades.
- README slimmed; the placeholder "Auditoria / Audit" section removed.
- 48 smoke tests in `tests/test_helpers.py` (all passing).
- Added `status_searching`, `status_downloading`, `status_results` keys to `idioma.json` (PT + EN).

---

## [v1.0.0] — Base inicial / Initial baseline

- GUI Tkinter, busca em 8 fontes acadêmicas.
- Exportação CSV + BibTeX.
- Download de PDF open access.
- Multilíngue PT/EN.
- Sem threading: cada busca congelava a UI.
- Sem `User-Agent` identificado em todas as chamadas.
- Sem logging estruturado.
- `scriptSearchArticle.py` mantido como variante histórica.
