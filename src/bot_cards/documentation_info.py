from models.confluence import InfoServico
from bot_cards.formatting import finalizar_card, titulo

def construir_card_selecionar_servico(servicos: list[InfoServico]) -> dict:
    servicos.sort(key=lambda x: (x.chave_espaco, x.titulo))
    servico_choices = [
        {
            "title": f"{servico.chave_espaco} ({servico.titulo})",
            "value": servico.id_servico + "//" + servico.chave_espaco,
        }
        for servico in servicos
    ]
    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Selecione o serviço sobre o qual deseja obter informações:"),
                    {
                        "type": "Input.ChoiceSet",
                        "id": "servico_escolhido",
                        "label": "Serviço",
                        "isMultiSelect": False,
                        "choices": servico_choices,
                    },
                    {
                        "type": "Input.Text",
                        "id": "prompt_info_servico",
                        "label": "Pergunte algo sobre o serviço escolhido",
                        "placeholder": "ex. Como fazer upload?",
                        "isMultiline": True,
                    },
                ],
            }
        ],
    }
    card["actions"] = [
        {"type": "Action.Submit", "title": "Confirmar", "data": {"action": "confirmar_selecao_servico"}},
        {"type": "Action.Submit", "title": "Cancelar", "data": {"action": "cancelar_selecao_servico"}},
    ]
    return finalizar_card(card)