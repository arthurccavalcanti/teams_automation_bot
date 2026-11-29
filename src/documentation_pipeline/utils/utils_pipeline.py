from __future__ import annotations
from typing import Any

from models.docs_pipeline import RequestCriacaoPagina, RequestCriacaoServico
from models.confluence import InfoServico


def service_payload_from_card(data: dict[str, Any]) -> dict[str, Any]:
    requests_criacao_servicos = []
    requests_criacao_paginas = []

    novo_svc_titulo = data.get("novo_servico_titulo", "").strip()
    novo_svc_espaco = data.get("novo_servico_chave_espaco", "").strip()
    
    if novo_svc_titulo and novo_svc_espaco:
        requests_criacao_servicos.append({
            "chave_espaco": novo_svc_espaco,
            "titulo": novo_svc_titulo,
            "descricao": data.get("novo_servico_descricao", "").strip(),
            "labels": as_list(data.get("novo_servico_labels", ""))
        })

    nova_pag_titulo = data.get("nova_pagina_titulo", "").strip()
    nova_pag_espaco = data.get("nova_pagina_chave_espaco", "").strip()
    
    if nova_pag_titulo and nova_pag_espaco:
        requests_criacao_paginas.append({
            "chave_espaco": nova_pag_espaco,
            "titulo": nova_pag_titulo,
            "descricao": data.get("nova_pagina_descricao", "").strip(),
            "id_servico": data.get("nova_pagina_servico", "").strip(),
            "labels": as_list(data.get("nova_pagina_labels", ""))
        })

    return {
        "ids_paginas": as_list(data.get("ids_paginas")),
        "requests_criacao_servicos": requests_criacao_servicos,
        "requests_criacao_paginas": requests_criacao_paginas,
        "cancelar": data.get("action") == "cancel"
    }


def as_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [str(value)]


def _indexed_field_keys(user_data: dict[str, Any], prefix: str) -> list[str]:
    indices: list[str] = []
    for key in user_data.keys():
        if key.startswith(prefix):
            indices.append(key.split("_")[-1])
    return indices


def parse_requests_criacao_servicos(user_data: dict[str, Any]) -> list[RequestCriacaoServico]:
    requests: list[RequestCriacaoServico] = []
    for idx in _indexed_field_keys(user_data, "novo_servico_chave_espaco_"):
        chave_espaco = str(user_data.get(f"novo_servico_chave_espaco_{idx}") or "").strip()
        titulo = str(user_data.get(f"novo_servico_titulo_{idx}") or "").strip()
        if not chave_espaco or not titulo:
            continue
        requests.append(
            RequestCriacaoServico.from_payload(
                {
                    "chave_espaco": chave_espaco,
                    "titulo": titulo,
                    "descricao": str(user_data.get(f"novo_servico_descricao_{idx}") or "").strip(),
                    "labels": as_list(user_data.get(f"novo_servico_labels_{idx}", "")),
                }
            )
        )
    return requests


def parse_requests_criacao_paginas(user_data: dict[str, Any], 
                                   servicos: list[InfoServico]) -> list[RequestCriacaoPagina]:
    requests: list[RequestCriacaoPagina] = []
    servicos_por_id = {servico.id_servico: servico for servico in servicos}
    for idx in _indexed_field_keys(user_data, "nova_pagina_titulo_"):
        titulo = str(user_data.get(f"nova_pagina_titulo_{idx}") or "").strip()
        id_servico = str(user_data.get(f"nova_pagina_servico_{idx}") or "").strip()
        descricao = str(user_data.get(f"nova_pagina_descricao_{idx}") or "").strip()
        if not id_servico or not titulo or not descricao:
            continue

        servico = servicos_por_id.get(id_servico)
        if not servico:
            continue
        chave_espaco = servico.chave_espaco        
        if not chave_espaco:
            continue

        requests.append(
            RequestCriacaoPagina.from_payload(
                {
                    "chave_espaco": chave_espaco,
                    "titulo": titulo,
                    "descricao": descricao,
                    "id_servico": id_servico,
                    "labels": as_list(user_data.get(f"nova_pagina_labels_{idx}", "")),
                }
            )
        )
    return requests


def parse_associacoes_paginas(user_data: dict[str, Any]) -> list[dict[str, str]]:
    associacoes: list[dict[str, str]] = []
    for idx in _indexed_field_keys(user_data, "associacao_pagina_"):
        id_pagina = str(user_data.get(f"associacao_pagina_{idx}") or "").strip()
        id_servico = str(user_data.get(f"associacao_servico_{idx}") or "").strip()
        if not id_pagina or not id_servico:
            continue
        associacoes.append({"id_pagina": id_pagina, "id_servico": id_servico})
    return associacoes


def servico_key(chave_espaco: str, titulo: str) -> tuple[str, str]:
    return (chave_espaco.strip().lower(), titulo.strip().lower())

def pagina_key(chave_espaco: str, titulo: str) -> tuple[str, str]:
    return (chave_espaco.strip().lower(), titulo.strip().lower())

def servicos_existentes_keys(servicos: list[InfoServico]) -> set[tuple[str, str]]:
    return {servico_key(s.chave_espaco, s.titulo) for s in servicos}

def paginas_existentes_keys(servicos: list[InfoServico]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for servico in servicos:
        for pagina in servico.paginas_documentacao:
            keys.add(pagina_key(servico.chave_espaco, pagina.titulo_pagina))
    return keys

def validar_requests_servicos(requests: list[RequestCriacaoServico],
                              servicos: list[InfoServico]) -> str | None:
    vistos = set(servicos_existentes_keys(servicos))
    for request in requests:
        key = servico_key(request.chave_espaco, request.titulo)
        if key in vistos:
            return f"Serviço duplicado: {request.titulo} no espaço {request.chave_espaco}"
        vistos.add(key)
    return None


def validar_requests_paginas(
    requests: list[RequestCriacaoPagina],
    servicos: list[InfoServico],
) -> str | None:
    vistos = set(paginas_existentes_keys(servicos))
    servicos_por_id = {servico.id_servico: servico for servico in servicos}
    for request in requests:
        key = pagina_key(request.chave_espaco, request.titulo)
        if key in vistos:
            return f"Página duplicada: {request.titulo} no espaço {request.chave_espaco}"
        if request.id_servico:
            servico = servicos_por_id.get(request.id_servico)
            if not servico:
                return f"Serviço {request.id_servico} não encontrado"
            if servico.chave_espaco != request.chave_espaco:
                return f"Serviço {servico.titulo} não pertence ao espaço {request.chave_espaco}"
        vistos.add(key)
    return None


def validar_associacoes_paginas(associacoes: list[dict[str, str]],
                                servicos: list[InfoServico],
                                paginas: list[dict[str, str]]) -> str | None:
    paginas_por_id = {pagina["id"]: pagina for pagina in paginas}
    servicos_por_id = {servico.id_servico: servico for servico in servicos}
    paginas_vistas: set[str] = set()
    paginas_mapeadas = {
        pagina.id_pagina
        for servico in servicos
        for pagina in servico.paginas_documentacao
    }

    for associacao in associacoes:
        id_pagina = associacao["id_pagina"]
        id_servico = associacao["id_servico"]
        if id_pagina in paginas_vistas:
            return "Cada página deve ser associada a apenas um serviço"
        if id_pagina in paginas_mapeadas:
            return f"Página {id_pagina} já está mapeada"
        pagina = paginas_por_id.get(id_pagina)
        servico = servicos_por_id.get(id_servico)
        if not pagina or not servico:
            return "Associação inválida entre página e serviço"
        if pagina["chave_espaco"] != servico.chave_espaco:
            return f"Página e serviço devem pertencer ao mesmo espaço ({pagina['chave_espaco']})"
        paginas_vistas.add(id_pagina)

    return None
