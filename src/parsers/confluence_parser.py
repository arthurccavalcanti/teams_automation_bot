from __future__ import annotations

import html
import re
import unicodedata
from typing import Any

from bs4 import BeautifulSoup

from models.confluence import (
    InfoPaginaDocumentacao,
    MapeamentoEspacoRepositorio,
    InfoServico,
)

_STORAGE_ROOT = "storage-root"
_XML_DECL = '<?xml version="1.0" encoding="utf-8"?>'


def parse_storage(html: str) -> BeautifulSoup:
    """Wrapper para XMLParser não ignorar elementos irmãos:
       ex. <?xml> <!-- top level -->
             <p>text</p>   <!-- sem wrapper, parser pegaria apenas primeiro elemento -->
             <div>...</div>
           </xml>
    """
    wrapped = f"<{_STORAGE_ROOT}>{html}</{_STORAGE_ROOT}>"
    soup = BeautifulSoup(wrapped, "html.parser")
    if soup.find(_STORAGE_ROOT) is None:
        soup = BeautifulSoup(wrapped, "xml")
    return soup


def serialize_storage(soup: BeautifulSoup) -> str:
    root = soup.find(_STORAGE_ROOT)
    if root is None:
        return str(soup).replace(_XML_DECL, "").strip()
    return "".join(str(child) for child in root.children).strip()


def _new_storage_soup() -> tuple[BeautifulSoup, Any]:
    soup = parse_storage("")
    return soup, soup.find(_STORAGE_ROOT)


def parse_mapeamento_espacos(html: str) -> list[MapeamentoEspacoRepositorio]:
    soup = parse_storage(html)
    mapeamentos: list[MapeamentoEspacoRepositorio] = []

    tabela = _get_tabela_mapeamento_espacos(soup)
    if tabela is None:
        raise ValueError("Tabela de mapeamento não encontrada")
    
    rows = tabela.find_all("tr")
    header_cells = [_normalize_header(cell.get_text()) for cell in rows[0].find_all(["th", "td"])]

    for row in rows[1:]:
        cells = row.find_all(["td", "th"])
        mapeamento = _parse_linha_mapeamento_espaco(cells, header_cells)
        if mapeamento:
            mapeamentos.append(mapeamento)

    return mapeamentos


def adicionar_linha_mapeamento_espacos(html: str, mapeamento: MapeamentoEspacoRepositorio) -> str:
    soup = parse_storage(html)
    table = _get_tabela_mapeamento_espacos(soup)
    if table is None:
        raise ValueError("Tabela de mapeamento não encontrada")

    tbody = table.find("tbody") or table
    row = soup.new_tag("tr")
    cells = [
        # Espaço Confluence
        _text_cell(soup, mapeamento.chave_espaco),
        # URL do Espaço
        _link_cell(soup, mapeamento.chave_espaco, mapeamento.url_espaco),
        # Repositório Bitbucket
        _link_cell(soup, mapeamento.bitbucket_repo, mapeamento.url_bitbucket_repo),
        # Página de Mapeamento de Serviços
        _text_cell(soup, mapeamento.pagina_mapeamento_servicos),
        # Notas
        _text_cell(soup, mapeamento.notas),
    ]
    for cell in cells:
        row.append(cell)
    tbody.append(row)
    return serialize_storage(soup)


def criar_pagina_mapeamento_espacos_html() -> str:
    soup, root = _new_storage_soup()
    root_div = soup.new_tag("div")
    root.append(root_div)
    header = soup.new_tag("h1")
    header.string = "Mapeamento de Espaços Confluence e Repositórios"
    root_div.append(header)
    table = soup.new_tag("table")
    root_div.append(table)
    tbody = soup.new_tag("tbody")
    table.append(tbody)
    row = soup.new_tag("tr")
    for label in (
        "Espaço Confluence",
        "URL do Espaço",
        "Repositório Bitbucket",
        "Página de Mapeamento de Serviços",
        "Notas",
    ):
        row.append(_text_cell(soup, label))
    tbody.append(row)
    return serialize_storage(soup)


def criar_pagina_mapeamento_servicos_html(chave_espaco: str) -> str:
    soup, root = _new_storage_soup()
    root_div = soup.new_tag("div")
    root.append(root_div)
    header = soup.new_tag("h1")
    header.string = f"Mapeamento de Serviços para o Espaço {chave_espaco}"
    root_div.append(header)
    table = soup.new_tag("table")
    root_div.append(table)
    tbody = soup.new_tag("tbody")
    table.append(tbody)
    row = soup.new_tag("tr")
    cells = [
        _text_cell(soup, "ID Serviço"),
        _text_cell(soup, "Descrição"),
        _text_cell(soup, "Título"),
        _text_cell(soup, "Labels"),
        _text_cell(soup, "Caminhos dos Repositórios"),
        _text_cell(soup, "Páginas de Documentação")
    ]
    for cell in cells:
        row.append(cell)
    tbody.append(row)
    return serialize_storage(soup)


def parse_mapeamento_servicos(html: str, *, chave_espaco: str) -> list[InfoServico]:
    soup = parse_storage(html)
    services: list[InfoServico] = []

    table = _get_tabela_mapeamento_servicos(soup)
    if table is None:
        raise ValueError("Tabela de mapeamento de serviços não encontrada")
    
    rows = table.find_all("tr")
    header_cells = [_normalize_header(cell.get_text()) for cell in rows[0].find_all(["th", "td"])]
    for row in rows[1:]:
        cells = row.find_all(["td", "th"])
        service = _parse_linha_mapeamento_servico(cells, header_cells, chave_espaco)
        if service:
            service.paginas_documentacao = _get_paginas_documentacao(soup, service.id_servico)
            services.append(service)
    return services



def adicionar_linha_mapeamento_servico(html: str, service: InfoServico, *, base_url: str,) -> str:
    soup = parse_storage(html)
    table = _get_tabela_mapeamento_servicos(soup)
    if table is None:
        raise ValueError("Tabela de mapeamento não encontrada")
        
    tbody = table.find("tbody") or table
    row = soup.new_tag("tr")
    doc_pages = ", ".join(
        f'<a href="{p.url_pagina or f"{base_url}/wiki/pages/viewpage.action?pageId={p.id_pagina}"}">{p.descricao_pagina or p.id_pagina}</a>'
        for p in service.paginas_documentacao
    ) or ""
    cells = [
        _text_cell(soup, service.id_servico),
        _text_cell(soup, service.descricao_servico),
        _text_cell(soup, service.titulo),
        _text_cell(soup, ", ".join(service.labels)),
        _text_cell(soup, ", ".join(service.repository_paths)),
        BeautifulSoup(f"<td>{doc_pages}</td>", "xml").td,
    ]
    for cell in cells:
        row.append(cell)
    tbody.append(row)
    return serialize_storage(soup)


def adicionar_pagina_mapeamento_servico(html: str, service_id: str, 
                                        page: InfoPaginaDocumentacao, *, chave_espaco: str) -> str:
    soup = parse_storage(html)
    table = _get_tabela_paginas_documentacao(soup, service_id)
    if table is None:
        table = _criar_tabela_paginas_documentacao(soup, service_id)

    tbody = table.find("tbody") or table
    row = soup.new_tag("tr")
    cells = [
        _text_cell(soup, service_id),
        _text_cell(soup, page.id_pagina),
        _text_cell(soup, page.descricao_pagina),
        _link_cell(
            soup,
            page.url_pagina or page.titulo_pagina,
            page.url_pagina or "",
        ),
        _confluence_internal_link_cell(soup, page.titulo_pagina, chave_espaco),
    ]
    for cell in cells:
        row.append(cell)
    tbody.append(row)
    return serialize_storage(soup)

    
# =======================
# Funções auxiliares
# =======================

def _is_cabecalho_tabela_mapeamento_espacos(headers: list[str]) -> bool:
    joined = " ".join(headers)
    return (
        "espaco confluence" in joined
        and "repositorio bitbucket" in joined
        and "pagina de mapeamento de servicos" in joined
        and "notas" in joined
    )


def _get_tabela_mapeamento_espacos(soup: BeautifulSoup) -> Any | None:
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        headers = [_normalize_header(cell.get_text()) for cell in rows[0].find_all(["th", "td"])]
        if _is_cabecalho_tabela_mapeamento_espacos(headers):
            return table
    return None


def _parse_linha_mapeamento_espaco(cells: list[Any], 
                                   headers: list[str],) -> MapeamentoEspacoRepositorio | None:
    values = [_cell_text(cell) for cell in cells]
    hrefs = [_cell_href(cell) for cell in cells]
    data = dict(zip(headers, values, strict=False))
    links = dict(zip(headers, hrefs, strict=False))

    chave_espaco = (data.get("espaco confluence") or "").strip()
    url_espaco = (links.get("url do espaco") or "").strip()
    url_repo = (links.get("repositorio bitbucket") or data.get("repositorio bitbucket") or "").strip()
    services_page = (data.get("pagina de mapeamento de servicos") or "").strip()
    notes = (data.get("notas") or "").strip()

    if not chave_espaco or not url_repo or not services_page:
        return None

    bitbucket_repo = url_repo.lower().removeprefix("https://bitbucket.org/").rstrip("/")
    if "/" in bitbucket_repo:
        bitbucket_repo = bitbucket_repo.split("/")[-1]

    return MapeamentoEspacoRepositorio(
        url_espaco=url_espaco or chave_espaco,
        url_bitbucket_repo=url_repo,
        chave_espaco=chave_espaco,
        bitbucket_repo=bitbucket_repo,
        pagina_mapeamento_servicos=services_page,
        notas=notes,
    )


def _is_cabecalho_tabela_mapeamento_servicos(headers: list[str]) -> bool:
    joined = " ".join(headers)
    return (
        "id servico" in joined
        and "descricao" in joined
        and "titulo" in joined
        and "labels" in joined
        and "caminhos dos repositorios" in joined
        and "paginas de documentacao" in joined
    )


def _get_tabela_mapeamento_servicos(soup: BeautifulSoup) -> Any | None:
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        headers = [_normalize_header(cell.get_text()) for cell in rows[0].find_all(["th", "td"])]
        if _is_cabecalho_tabela_mapeamento_servicos(headers):
            return table
    return None
   

def _parse_linha_mapeamento_servico(cells: list[Any], 
                                    headers: list[str], chave_espaco: str) -> InfoServico | None:
    values = [_cell_text(cell) for cell in cells]
    data = dict(zip(headers, values, strict=False))

    id_servico = data.get("id servico")
    descricao = data.get("descricao")
    titulo = data.get("titulo")
    labels = data.get("labels")
    caminhos_repositorios = data.get("caminhos dos repositorios")

    if not id_servico or not descricao or not titulo or not labels or not caminhos_repositorios:
        return None

    return InfoServico(
        id_servico=id_servico,
        titulo=titulo,
        descricao_servico=descricao,
        chave_espaco=chave_espaco,
        labels=_split_list(labels),
        repository_paths=_split_list(caminhos_repositorios)
    )


def _get_paginas_documentacao(soup: BeautifulSoup, id_servico: str) -> list[InfoPaginaDocumentacao]:
    table = _get_tabela_paginas_documentacao(soup, id_servico)
    if table is None:
        return []

    paginas_documentacao: list[InfoPaginaDocumentacao] = []
    rows = table.find_all("tr")
    header_cells = [_normalize_header(cell.get_text()) for cell in rows[0].find_all(["th", "td"])]
    for row in rows[1:]:
        cells = row.find_all(["td", "th"])
        pagina_documentacao = _parse_linha_pagina_documentacao(cells, header_cells)
        if pagina_documentacao:
            paginas_documentacao.append(pagina_documentacao)
    return paginas_documentacao


def _get_tabela_paginas_documentacao(soup: BeautifulSoup, id_servico: str) -> Any | None:
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue

        headers = [_normalize_header(cell.get_text()) for cell in rows[0].find_all(["th", "td"])]
        joined = " ".join(headers)
        is_tabela_paginas_documentacao = (
            "id servico" in joined
            and "id pagina" in joined
            and "descricao" in joined
            and "url" in joined
            and "titulo" in joined
        )
        if not is_tabela_paginas_documentacao:
            continue
        for row in rows[1:]:
            row_cells = row.find_all(["td", "th"])
            if not row_cells:
                continue
            row_data = dict(
                zip(headers, [_cell_text(cell) for cell in row_cells], strict=False)
            )
            if row_data.get("id servico") == id_servico:
                return table
        if len(rows) == 1:
            prev = table.find_previous(["h2", "h3"])
            if prev and id_servico in (prev.get_text(strip=True) or ""):
                return table
    return None


def _parse_linha_pagina_documentacao(cells: list[Any], headers: list[str]) -> InfoPaginaDocumentacao:
    values = [_cell_text(cell) for cell in cells]
    data = dict(zip(headers, values, strict=False))

    id_pagina = data.get("id pagina")
    descricao_pagina = data.get("descricao")
    url_pagina = data.get("url") or ""
    link_hrefs = [_cell_href(cell) for cell in cells]
    link_data = dict(zip(headers, link_hrefs, strict=False))
    if not url_pagina:
        url_pagina = (link_data.get("url") or "").strip()
    titulo_pagina = data.get("titulo")
    if not id_pagina or not descricao_pagina or not url_pagina:
        return None

    return InfoPaginaDocumentacao(
        id_pagina=id_pagina,
        titulo_pagina=titulo_pagina,
        descricao_pagina=descricao_pagina,
        url_pagina=url_pagina
    )


def _normalize_header(text: str) -> str:
    decoded = html.unescape(text or "").replace("\xa0", " ")
    collapsed = " ".join(decoded.split())
    folded = "".join(
        ch for ch in unicodedata.normalize("NFKD", collapsed) if not unicodedata.combining(ch)
    )
    return folded.lower()


def _split_list(raw: str) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in re.split(r"[,;]", raw) if part.strip()]


def _cell_text(cell: Any) -> str:
    text = html.unescape(cell.get_text(strip=True))
    if text:
        return text
    # Links internos (<ac:link><ri:page ri:content-title="..."/></ac:link>) não têm texto:
    # o título da página fica no atributo.
    ref = cell.find(attrs={"ri:content-title": True})
    return html.unescape(str(ref.get("ri:content-title") or "")).strip() if ref else ""


def _cell_href(cell: Any) -> str:
    link = cell.find("a")
    if link and link.get("href"):
        return str(link.get("href"))
    return _cell_text(cell)


def _criar_tabela_paginas_documentacao(soup: BeautifulSoup, service_id: str) -> Any:
    root = soup.find("div") or soup
    section = soup.new_tag("h2")
    section.string = f"Páginas de documentação — serviço {service_id}"
    root.append(section)
    table = soup.new_tag("table")
    root.append(table)
    tbody = soup.new_tag("tbody")
    table.append(tbody)
    header_row = soup.new_tag("tr")
    for label in ("ID Serviço", "ID Página", "Descrição", "URL", "Título"):
        header_row.append(_text_cell(soup, label))
    tbody.append(header_row)
    return table


def _link_cell(soup: BeautifulSoup, text: str, href: str) -> Any:
    td = soup.new_tag("td")
    link = soup.new_tag("a", href=href)
    link.string = text
    td.append(link)
    return td

def _confluence_internal_link_cell(soup: BeautifulSoup, page_title: str, space_key: str) -> Any:
    td = soup.new_tag("td")
    
    ac_link = soup.new_tag("ac:link")
    ri_page = soup.new_tag("ri:page", **{"ri:content-title": page_title, "ri:space-key": space_key})
    ac_link.append(ri_page)
    
    td.append(ac_link)
    return td


def _text_cell(soup: BeautifulSoup, text: str) -> Any:
    td = soup.new_tag("td")
    td.string = text
    return td