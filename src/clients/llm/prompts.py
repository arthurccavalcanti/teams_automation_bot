from __future__ import annotations

from datetime import datetime, timezone

from models.bitbucket import MudancasGit
from models.docs_pipeline import RequestGeracaoDocumento


SYSTEM_PROMPT = """
Atualize ou crie a documentação com base na página fornecida (se houver)
e nas mudanças de código resumidas. Gere apenas HTML no formato de armazenamento do Confluence
(XHTML storage format, sem blocos de código Markdown e sem texto conversacional).

Obrigatório em cada saída:
1) Registro de alterações (changelog) com:
    - data e hora das alterações (ISO-8601 UTC fornecido no contexto)
    - nome(s) da(s) branch(es) do Bitbucket
    - autor(es)
2) Breve resumo de como o serviço funcionava ANTES das alterações
3) Regras de negócio/comportamento atualizadas, refletindo as mudanças

Regras:
- Documente apenas o que o diff (ou o resumo dele) e a página existente embasam.
- Ao criar nova documentação, abranja apenas as seções alteradas.
- Preserve o conteúdo existente útil ao atualizar; integre as alterações de forma limpa.
"""

MAP_SYSTEM_PROMPT = """Extraia o significado funcional e técnico do diff deste pull request.
Seja objetivo e conciso.
Ignore mudanças triviais como espaços, formatação ou correção de typos."""

MAP_USER_PROMPT = """Analise o seguinte trecho de git diff e resuma as mudanças técnicas.
Foque em novas funcionalidades, lógica de negócio alterada, APIs e dependências.
Agrupe pelos arquivos modificados.

Trecho do Git Diff:
{chunk}
"""

USER_PROMPT = """Modo: {mode}

Data/hora das alterações (use esta no changelog): {changed_at}

### 1. Metadados
- Ticket: {ticket_key} — {ticket_summary}
- Contexto: {ticket_description}
- Autores: {authors}
- Branches: {branches}
- Repo: {repo}
- ID do serviço/página: {service_id}
- Título da página: {page_title}

### 2. Resumo das mudanças de código
{map_summaries_combined}

### 3. Documentação Confluence existente (storage format)
{existing_docs}

### Instruções
1. Analise o resumo das mudanças para entender o que foi construído ou alterado.
2. Se estiver atualizando, não reescreva a página do zero. Insira a nova lógica nas seções adequadas e atualize fatos desatualizados.
3. Se estiver criando, estruture com seções aplicáveis: Visão geral, Regras de negócio, API/Rotas e Dependências, além do changelog obrigatório.
4. A saída deve ser apenas XHTML no formato de armazenamento do Confluence. Sem preâmbulo.
"""


def authors_and_branches(change: MudancasGit) -> tuple[str, str]:
    authors = change.pr.autor or "desconhecido"
    branches = ", ".join(
        part for part in (change.pr.branch_origem, change.pr.branch_destino) if part
    ) or "desconhecida"
    return authors, branches


def build_user_prompt(request: RequestGeracaoDocumento, diff_context: str) -> str:
    change = request.mudancas_git
    authors, branches = authors_and_branches(change)
    mode = (
        "CRIAR nova documentação para as seções alteradas"
        if not request.is_update
        else "ATUALIZAR documentação existente"
    )
    return USER_PROMPT.format(
        mode=mode,
        changed_at=datetime.now(timezone.utc).isoformat(),
        ticket_key=request.ticket_key,
        ticket_summary=request.resumo_ticket,
        ticket_description=request.descricao_ticket or "(sem descrição)",
        authors=authors,
        branches=branches,
        repo=change.pr.repo or change.repo_url or "desconhecido",
        service_id=request.id_servico or "desconhecido",
        page_title=request.titulo_pagina or request.id_servico or "Nova documentação",
        map_summaries_combined=diff_context,
        existing_docs=request.corpo_existente or "(não há documentação existente)",
    )


SERVICE_INFO_SYSTEM_PROMPT = """
Você responde perguntas sobre serviços internos com base exclusivamente na documentação
Confluence fornecida no contexto. Responda de forma clara e objetiva.
Se a documentação não contiver informação suficiente para responder, diga isso explicitamente
e indique o que falta. Não invente detalhes nem cite fontes externas ao contexto.
"""

SERVICE_INFO_USER_PROMPT = """### Documentação do serviço

{context}

### Pergunta

{question}
"""

SERVICE_CONTEXT_MAP_SYSTEM_PROMPT = """Você resume trechos de documentação.
Extraia apenas fatos úteis para responder perguntas sobre o serviço. Seja conciso."""

SERVICE_CONTEXT_MAP_USER_PROMPT = """Resuma o trecho abaixo para consulta posterior.

{chunk}
"""
