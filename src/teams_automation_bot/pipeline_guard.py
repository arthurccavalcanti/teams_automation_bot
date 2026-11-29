"""Regras de aceitação das ações de card da pipeline.

Cada ação só é aceita quando a execução está no status esperado; assim um card antigo
(por exemplo "Criar serviços" clicado enquanto a pipeline já está em outra etapa) não
dispara nada. Um lock por execução evita processar dois cliques ao mesmo tempo.
"""
from __future__ import annotations

from models.docs_pipeline import PipelineStatus as S

_ESPACOS = frozenset({S.AWAITING_SPACE_SELECTION})
_SERVICOS = frozenset({S.AWAITING_SERVICE_SELECTION})

ACTION_STATUSES: dict[str, frozenset[S]] = {
    "listar_espacos": frozenset({S.RECEIVED}),
    # Etapa de espaços
    "enviar_inputs_associacao_espacos": _ESPACOS,
    "associar_espacos_repositorios": _ESPACOS,
    "enviar_selecao_espacos": _ESPACOS,
    "enviar_inputs_criacao_espacos": _ESPACOS,
    "criar_espacos": _ESPACOS,
    "selecionar_espacos": _ESPACOS,
    # Etapa de serviços e páginas
    "enviar_inputs_criacao_servicos": _SERVICOS,
    "criar_servicos": _SERVICOS,
    "enviar_prompt_criacao_paginas": _SERVICOS,
    "enviar_inputs_criacao_paginas": _SERVICOS,
    "criar_paginas": _SERVICOS,
    "enviar_inputs_associacao_paginas": _SERVICOS,
    "associar_paginas_a_servicos": _SERVICOS,
    "enviar_selecao_paginas": _SERVICOS,
    "selecionar_paginas": _SERVICOS,
    "gerar_rascunhos": _SERVICOS,
    # Revisão
    "aprovar_rascunhos": frozenset({S.AWAITING_APPROVAL}),
    "rejeitar_rascunhos": frozenset({S.AWAITING_APPROVAL}),
    # Cancelar vale em qualquer etapa que espera o usuário (e após erro).
    "cancelar": frozenset({S.RECEIVED, S.AWAITING_SPACE_SELECTION, S.AWAITING_SERVICE_SELECTION,
                           S.AWAITING_APPROVAL, S.FAILED}),
}


def acao_permitida(action: str, status: S) -> bool:
    return status in ACTION_STATUSES.get(action, frozenset())


class RunLocks:
    """Lock por execução, em memória do processo (um único worker uvicorn).
       Se há vários workers, usar Redis lock.
    """

    def __init__(self) -> None:
        self._ocupados: set[str] = set()

    def try_acquire(self, run_id: str) -> bool:
        if run_id in self._ocupados:
            return False
        self._ocupados.add(run_id)
        return True

    def release(self, run_id: str) -> None:
        self._ocupados.discard(run_id)

    def is_locked(self, run_id: str) -> bool:
        return run_id in self._ocupados


run_locks = RunLocks()
