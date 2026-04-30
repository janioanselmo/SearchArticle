# SearchArticle

## 🇧🇷 PT-BR

Aplicativo desktop em Python para buscar artigos científicos em múltiplas bases abertas, exportar resultados em CSV/BibTeX e baixar PDFs open access quando uma fonte disponibiliza link permitido.

### Visão Geral

O projeto oferece interface gráfica com `tkinter` para pesquisar artigos por palavra-chave, intervalo de anos e autor. A aplicação centraliza resultados de diferentes fontes acadêmicas, remove duplicatas por DOI/título e ajuda na organização inicial de referências bibliográficas.

### Funcionalidades

- Busca em OpenAlex, Semantic Scholar, Europe PMC, Crossref, PubMed, arXiv, DOAJ e CORE.
- Resolução adicional de PDF open access via Unpaywall quando o artigo possui DOI.
- Download de PDF selecionado quando existe `pdf_url`.
- Interface multilíngue com suporte a português e inglês via `idioma.json`.
- Filtros por palavra-chave, ano inicial, ano final e autor.
- Tabela de resultados ordenável.
- Exportação para `.csv`.
- Exportação para `.bib` em formato BibTeX.

### Estrutura

| Arquivo | Descrição |
| --- | --- |
| `searchArticle.py` | Aplicação principal com interface, buscas, exportações e download |
| `scriptSearchArticle.py` | Versão alternativa/legada do fluxo de busca |
| `idioma.json` | Textos da interface em português e inglês |
| `requirements.txt` | Dependências Python do projeto |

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

Essa chave ajuda a reduzir erros HTTP `429` por limite de taxa.

### Fontes Acadêmicas

| Fonte | Uso |
| --- | --- |
| OpenAlex | Descoberta ampla, metadados, DOI e links open access |
| Semantic Scholar | Relevância, autores, DOI e `openAccessPdf` |
| Europe PMC | Literatura biomédica, texto completo e PDF open access |
| CORE | Repositórios open access e texto completo, mediante API key |
| Crossref | Metadados DOI, licenças e links de texto completo |
| PubMed | Metadados biomédicos |
| arXiv | Preprints e PDF direto |
| DOAJ | Periódicos open access |
| Unpaywall | Resolução de PDF open access por DOI |

### Observações Técnicas

- O e-mail usado nas APIs é `anselmo.janio@gmail.com`.
- As buscas dependem de APIs públicas e podem falhar por limite de taxa, indisponibilidade externa ou ausência de internet.
- Registros sem DOI são aceitos, mas a resolução via Unpaywall só funciona quando existe DOI.
- Execute preferencialmente com Python 3.10 ou superior.

### Licença

Consulte a licença definida no repositório remoto do projeto.

---

## 🇺🇸 English

Desktop Python application for searching scientific articles across multiple open databases, exporting results to CSV/BibTeX, and downloading open access PDFs when a permitted source provides a link.

### Overview

The project provides a `tkinter` GUI to search articles by keyword, year range and author. It centralizes results from several academic sources, removes duplicates by DOI/title and helps organize initial bibliographic references.

### Features

- Search in OpenAlex, Semantic Scholar, Europe PMC, Crossref, PubMed, arXiv, DOAJ and CORE.
- Additional open access PDF resolution through Unpaywall when the article has a DOI.
- PDF download when a `pdf_url` is available.
- Multilingual interface with Portuguese and English support through `idioma.json`.
- Filters by keyword, start year, end year and author.
- Sortable results table.
- Export to `.csv`.
- Export to `.bib` in BibTeX format.

### Structure

| File | Description |
| --- | --- |
| `searchArticle.py` | Main GUI application with search, export and PDF download |
| `scriptSearchArticle.py` | Alternative/legacy search workflow |
| `idioma.json` | Interface text in Portuguese and English |
| `requirements.txt` | Python dependencies |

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

This key helps reduce HTTP `429` rate limit errors.

### Academic Sources

| Source | Use |
| --- | --- |
| OpenAlex | Broad discovery, metadata, DOI and open access links |
| Semantic Scholar | Relevance, authors, DOI and `openAccessPdf` |
| Europe PMC | Biomedical literature, full text and open access PDF |
| CORE | Open access repositories and full text, with API key |
| Crossref | DOI metadata, licenses and full text links |
| PubMed | Biomedical metadata |
| arXiv | Preprints and direct PDF |
| DOAJ | Open access journals |
| Unpaywall | Open access PDF resolution by DOI |

### Technical Notes

- The API e-mail is `anselmo.janio@gmail.com`.
- Searches depend on public APIs and may fail due to rate limits, external downtime or lack of internet.
- Records without DOI are accepted, but Unpaywall resolution only works when a DOI exists.
- Prefer Python 3.10 or newer.

### License

See the license defined in the remote repository.

### Auditoria / Audit
#### PT-BR
- A integracao com APIs publicas precisa de tratamento explicito para rate limit, indisponibilidade e falhas de rede.
- O e-mail da API e eventuais chaves de acesso devem ficar documentados fora do codigo fonte.
- A reproducibilidade do ambiente Python deve ser travada por versao e requisitos.
- Se houver saida em arquivo, o formato final precisa ser consistente entre execucoes.
#### EN
- Integration with public APIs needs explicit handling for rate limits, downtime and network failures.
- The API email and any access keys should be documented outside source code.
- Python environment reproducibility should be pinned by version and requirements.
- If output is written to disk, the final format needs to stay consistent across runs.

