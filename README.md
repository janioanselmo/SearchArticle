# SearchArticle

🔎 Aplicativo desktop em Python para buscar artigos científicos em múltiplas bases e exportar os resultados em CSV ou BibTeX.

## 📌 Visão geral

O projeto oferece uma interface gráfica com `tkinter` para pesquisar artigos por palavra-chave, intervalo de anos e autor. A aplicação centraliza resultados de diferentes fontes acadêmicas e facilita a organização inicial de referências bibliográficas.

## ✨ Funcionalidades

- Busca em **Crossref**, **PubMed**, **Semantic Scholar** e **arXiv**.
- Interface multilíngue com suporte a português e inglês via `idioma.json`.
- Filtros por palavra-chave, ano inicial, ano final e autor.
- Tabela de resultados ordenável.
- Exportação para `.csv`.
- Exportação para `.bib` em formato BibTeX.
- Estrutura principal orientada a classe em `searchArticle.py`.

## 📁 Estrutura

| Arquivo | Descrição |
| --- | --- |
| `searchArticle.py` | Aplicação principal com interface, buscas e exportações |
| `scriptSearchArticle.py` | Versão alternativa/legada do fluxo de busca |
| `idioma.json` | Textos da interface em português e inglês |
| `requirements.txt` | Dependências Python do projeto |

## 🛠️ Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## ▶️ Execução

```powershell
python searchArticle.py
```

## 🌐 Fontes acadêmicas

| Fonte | Status |
| --- | --- |
| Crossref | Implementado |
| PubMed | Implementado |
| Semantic Scholar | Implementado |
| arXiv | Implementado |
| IEEE | Marcado na interface, ainda sem integração efetiva |
| Scopus | Marcado na interface, ainda sem integração efetiva |

## 🧪 Observações técnicas

- `tkinter` já acompanha a maioria das instalações Python para Windows.
- As buscas dependem de APIs públicas e podem falhar por limite de taxa, indisponibilidade externa ou ausência de internet.
- O campo de e-mail usado pelo PubMed deve ser ajustado para um endereço real antes de uso intensivo.
- Para manter compatibilidade, execute preferencialmente com Python 3.10 ou superior.

## 📄 Licença

Consulte a licença definida no repositório remoto do projeto.
