from __future__ import annotations

from dataclasses import dataclass, field

@dataclass
class MapeamentoEspacoRepositorio:
    chave_espaco: str = ""
    url_espaco: str = ""
    bitbucket_repo: str = ""
    url_bitbucket_repo: str = ""
    pagina_mapeamento_servicos: str = ""
    notas: str = ""


@dataclass
class InfoPaginaDocumentacao:
    id_pagina: str
    titulo_pagina: str
    descricao_pagina: str = ""
    url_pagina: str = ""


@dataclass
class InfoServico:
    id_servico: str
    titulo: str
    descricao_servico: str = ""
    chave_espaco: str = ""
    labels: list[str] = field(default_factory=list)
    repository_paths: list[str] = field(default_factory=list)
    paginas_documentacao: list[InfoPaginaDocumentacao] = field(default_factory=list)


@dataclass
class EspacosConfluence:
    repositorios_mapeados: list[MapeamentoEspacoRepositorio] = field(default_factory=list)
    repositorios_nao_mapeados: list[str] = field(default_factory=list)
    espacos_disponiveis: list[dict[str, str]] = field(default_factory=list)
    espacos_nao_mapeados: list[dict[str, str]] = field(default_factory=list)
    espacos_selecionados: list[MapeamentoEspacoRepositorio] = field(default_factory=list)

