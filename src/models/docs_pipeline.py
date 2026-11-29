from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any

from dacite import Config, from_dict

from models.jira import JiraTicket
from models.bitbucket import MudancasGit
from models.confluence import EspacosConfluence, InfoServico


class PipelineStatus(str, Enum):
    RECEIVED = "RECEBIDO"
    AWAITING_SPACE_SELECTION = "AGUARDANDO SELEÇÃO DE ESPAÇOS"
    AWAITING_SERVICE_SELECTION = "AGUARDANDO SELEÇÃO DE SERVIÇOS"
    GENERATING = "GERANDO"
    AWAITING_APPROVAL = "AGUARDANDO APROVAÇÃO"
    PUBLISHED = "PUBLICADO"
    CANCELLED = "CANCELADO"
    SKIPPED = "IGNORADO"
    FAILED = "ERRO"


@dataclass
class PipelineRun:
    run_id: str
    status: PipelineStatus
    jira_ticket: JiraTicket
    mudancas_git: list[MudancasGit] = field(default_factory=list)
    
    espacos_confluence: EspacosConfluence | None = None
    servicos_confluence: list[InfoServico] = field(default_factory=list)
    ids_paginas_selecionadas: list[str] = field(default_factory=list)
    ids_paginas_rascunho: list[str] = field(default_factory=list)

    erro: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_storage_dict(cls, data: dict[str, Any]) -> PipelineRun:
        return from_dict(
            cls,
            data,
            config=Config(cast=[PipelineStatus]),
        )

    def to_storage_dict(self) -> dict[str, Any]:
        stored = asdict(self)
        stored["status"] = self.status.value
        return stored


# =================================
# REQUESTS DE CRIÇÃO CONFLUENCE
# ================================

@dataclass
class RequestCriacaoEspaco:
    novo_espaco_repo: str
    novo_espaco_chave: str
    novo_espaco_titulo: str
    novo_espaco_descricao: str = ""

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> RequestCriacaoEspaco:
        return from_dict(
            cls,
            payload,
            config=Config(cast=[]),
        )

@dataclass
class RequestCriacaoServico:
    chave_espaco: str
    titulo: str
    descricao: str = ""
    labels: list[str] = field(default_factory=list)

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> RequestCriacaoServico:
        return from_dict(cls, payload, config=Config(cast=[]))


@dataclass
class RequestCriacaoPagina:
    chave_espaco: str
    titulo: str
    descricao: str = ""
    id_servico: str = ""
    labels: list[str] = field(default_factory=list)

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> RequestCriacaoPagina:
        return from_dict(cls, payload, config=Config(cast=[]))


# =================================
# REQUESTS DE GERAÇÃO DE DOCUMENTO
# ================================

@dataclass
class RequestGeracaoDocumento:
    ticket_key: str
    resumo_ticket: str
    descricao_ticket: str

    id_servico: str | None
    id_pagina: str | None
    titulo_pagina: str | None
    corpo_existente: str | None
    mudancas_git: MudancasGit
    is_update: bool


@dataclass
class ResultadoGeracaoDocumento:
    titulo: str
    body_storage: str
    resumo_mudancas: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

