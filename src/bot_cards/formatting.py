"""Helpers de formatação de Adaptive Cards para o Teams.

A hierarquia é feita com TextBlock `style: "heading"` 
(Adaptive Cards 1.5, suportado pelo Teams)
e `size`/`weight`, que também servem de fallback para clientes mais antigos.
"""
from __future__ import annotations

from typing import Any

CARD_VERSION = "1.5"
CARD_SCHEMA = "http://adaptivecards.io/schemas/adaptive-card.json"
_TAMANHO_TITULO = {1: "Large", 2: "Medium", 3: "Default"}


def titulo(texto: str, nivel: int = 1) -> dict[str, Any]:
    return {
        "type": "TextBlock",
        "text": texto,
        "style": "heading",
        "size": _TAMANHO_TITULO.get(nivel, "Default"),
        "weight": "Bolder",
        "wrap": True,
    }


def texto(conteudo: str, **extra: Any) -> dict[str, Any]:
    return {"type": "TextBlock", "text": conteudo, "wrap": True, **extra}


def lista(itens: list[str], vazio: str = "(nenhum)") -> dict[str, Any]:
    """Lista com marcadores. No Teams, itens de lista são separados por \\n."""
    return texto("\n".join(f"- {item}" for item in itens) if itens else vazio)


def fatos(pares: list[tuple[str, str]]) -> dict[str, Any]:
    return {"type": "FactSet", "facts": [{"title": t, "value": v} for t, v in pares]}


def _normalizar(elemento: Any) -> None:
    if isinstance(elemento, list):
        for item in elemento:
            _normalizar(item)
        return
    if not isinstance(elemento, dict):
        return
    tipo = elemento.get("type")
    if tipo == "TextBlock":
        elemento["wrap"] = True
    elif tipo == "Input.ChoiceSet":
        # Quebra o texto das opções em vez de truncar com reticências.
        elemento["wrap"] = True
    for valor in elemento.values():
        if isinstance(valor, (list, dict)):
            _normalizar(valor)


def finalizar_card(card: dict[str, Any]) -> dict[str, Any]:
    card["type"] = "AdaptiveCard"
    card["$schema"] = CARD_SCHEMA
    card["version"] = CARD_VERSION
    card.setdefault("msteams", {})["width"] = "Full"
    _normalizar(card.get("body"))
    return card
