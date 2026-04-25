# SearchArticle

Aplicativo desktop em Python para buscar artigos científicos em múltiplas bases abertas, exportar resultados em CSV/BibTeX e baixar PDFs open access quando a fonte disponibiliza um link permitido.

## Visão Geral

O projeto oferece uma interface gráfica com `tkinter` para pesquisar artigos por palavra-chave, intervalo de anos e autor. A aplicação centraliza resultados de diferentes fontes acadêmicas, remove duplicatas por DOI/título e ajuda na organização inicial de referências bibliográficas para tese.

## Funcionalidades

- Busca em **OpenAlex**, **Semantic Scholar**, **Europe PMC**, **Crossref**, **PubMed**, **arXiv**, **DOAJ** e **CORE**.
- Resolução adicional de PDF open access via **Unpaywall** quando o artigo possui DOI.
- Download do PDF selecionado quando existe `pdf_url`.
- Interface multilíngue com suporte a português e inglês via `idioma.json`.
- Filtros por palavra-chave, ano inicial, ano final e autor.
- Tabela de resultados ordenável.
- Exportação para `.csv`.
- Exportação para `.bib` em formato BibTeX.

## Estrutura

| Arquivo | Descrição |
| --- | --- |
| `searchArticle.py` | Aplicação principal com interface, buscas, exportações e download de PDF |
| `scriptSearchArticle.py` | Versão alternativa/legada do fluxo de busca |
| `idioma.json` | Textos da interface em português e inglês |
| `requirements.txt` | Dependências Python do projeto |

## Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Execução

```powershell
python searchArticle.py
```

## CORE API

A integração com CORE exige chave de API. Para habilitar a busca nessa base, configure a variável de ambiente antes de executar:

```powershell
$env:CORE_API_KEY="sua_chave_core"
python searchArticle.py
```

Sem essa variável, o checkbox do CORE inicia desmarcado e a busca é ignorada.

## Semantic Scholar API

A busca no Semantic Scholar pode retornar erro HTTP `429` quando a API pública atinge limite de taxa. O aplicativo não interrompe mais a busca nesses casos: ele ignora temporariamente essa fonte e continua nas demais bases.

Para reduzir esse problema, solicite uma chave no Semantic Scholar e configure:

```powershell
$env:SEMANTIC_SCHOLAR_API_KEY="sua_chave_semantic_scholar"
python searchArticle.py
```

## Fontes Acadêmicas

| Fonte | Uso |
| --- | --- |
| OpenAlex | Descoberta ampla, metadados, DOI e links open access |
| Semantic Scholar | Relevância, autores, DOI e `openAccessPdf` |
| Europe PMC | Literatura biomédica, texto completo e PDF open access |
| CORE | Repositórios open access e texto completo, mediante API key |
| Crossref | Metadados DOI, licenças e links de texto completo quando informados |
| PubMed | Metadados biomédicos |
| arXiv | Preprints e PDF direto |
| DOAJ | Artigos de periódicos open access |
| Unpaywall | Resolução de PDF open access por DOI |

## Observações Técnicas

- O e-mail usado nas APIs é `anselmo.janio@gmail.com`, pois este é um projeto pessoal.
- As buscas dependem de APIs públicas e podem falhar por limite de taxa, indisponibilidade externa ou ausência de internet.
- Algumas bases retornam artigos sem DOI; esses registros são aceitos, mas a resolução de PDF via Unpaywall só funciona quando existe DOI.
- O download de PDF só é oferecido quando uma fonte retorna URL open access ou quando o Unpaywall encontra uma localização aberta.
- Para manter compatibilidade, execute preferencialmente com Python 3.10 ou superior.

## Licença

Consulte a licença definida no repositório remoto do projeto.
