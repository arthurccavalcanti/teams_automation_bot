from models.confluence import MapeamentoEspacoRepositorio
from parsers.confluence_parser import (
    adicionar_linha_mapeamento_espacos,
    criar_pagina_mapeamento_espacos_html,
    parse_mapeamento_espacos,
)

URL="https://example.atlassian.net"


def _row() -> MapeamentoEspacoRepositorio:
    return MapeamentoEspacoRepositorio(
        chave_espaco="MOCK1",
        url_espaco=f"{URL}/wiki/spaces/MOCK1",
        bitbucket_repo="repo-mock-1",
        url_bitbucket_repo="https://bitbucket.org/ws/repo-mock-1",
        pagina_mapeamento_servicos=(
            f"{URL}/wiki/spaces/MOCK1/pages/1/Map"
        ),
        notas="teste",
    )


def test_append_row_on_generated_template():
    html = criar_pagina_mapeamento_espacos_html()
    updated = adicionar_linha_mapeamento_espacos(html, _row())
    mapped = parse_mapeamento_espacos(updated)
    assert [item.chave_espaco for item in mapped] == ["MOCK1"]
    assert mapped[0].bitbucket_repo == "repo-mock-1"


def test_append_row_when_confluence_adds_sibling_paragraph():
    table = criar_pagina_mapeamento_espacos_html()
    cloud_body = (
        '<p class="auto-cursor-target"><br /></p>'
        + table
        + "<p />"
    )
    updated = adicionar_linha_mapeamento_espacos(cloud_body, _row())
    mapped = parse_mapeamento_espacos(updated)
    assert mapped[0].chave_espaco == "MOCK1"


def test_append_row_when_confluence_html_encodes_accents():
    cloud_body = (
        "<div><h1>Mapeamento de Espa&ccedil;os Confluence e Reposit&oacute;rios</h1>"
        "<table><tbody><tr>"
        "<td>Espa&ccedil;o Confluence</td>"
        "<td>URL do Espa&ccedil;o</td>"
        "<td>Reposit&oacute;rio Bitbucket</td>"
        "<td>P&aacute;gina de Mapeamento de Servi&ccedil;os</td>"
        "<td>Notas</td>"
        "</tr></tbody></table></div>"
    )
    updated = adicionar_linha_mapeamento_espacos(cloud_body, _row())
    mapped = parse_mapeamento_espacos(updated)
    assert mapped[0].chave_espaco == "MOCK1"


def test_append_row_with_th_and_paragraph_headers():
    cloud_body = """
    <table data-layout="default">
      <colgroup><col /><col /><col /><col /><col /></colgroup>
      <tbody>
        <tr>
          <th><p>Espaço Confluence</p></th>
          <th><p>URL do Espaço</p></th>
          <th><p>Repositório Bitbucket</p></th>
          <th><p>Página de Mapeamento de Serviços</p></th>
          <th><p>Notas</p></th>
        </tr>
      </tbody>
    </table>
    """
    updated = adicionar_linha_mapeamento_espacos(cloud_body, _row())
    mapped = parse_mapeamento_espacos(updated)
    assert mapped[0].chave_espaco == "MOCK1"
