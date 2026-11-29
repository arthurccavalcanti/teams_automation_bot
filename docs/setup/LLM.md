# LLM

As chamadas de completion passam pelo LiteLLM (`src/clients/llm/client.py`).

| Variável | Papel |
| --- | --- |
| `LITELLM_MODEL` | Prefixo do provedor mais ID do modelo |
| `LITELLM_API_KEY` | Chave bearer ou do provedor |
| `LITELLM_API_BASE` | URL base compatível com OpenAI. Deixe vazio quando o LiteLLM deve usar o padrão do provedor |

Defina também:

```text
LITELLM_TEMPERATURE=0.2
MAX_TOKEN_USAGE_PER_MONTH=100000
RESERVED_COMPLETION_TOKENS=4096
```

`MAX_TOKEN_USAGE_PER_MONTH` é a cota mensal por usuário armazenada no SQLite.
`RESERVED_COMPLETION_TOKENS` é subtraído do contexto do modelo quando o pipeline dimensiona os chunks de diff e Q&A.
A contagem de tokens para chunking usa o tokenizador do LiteLLM para `LITELLM_MODEL`.
O uso faturado é `response.usage` em cada completion.

---
## Gemini (Google AI Studio)

1. Abra [https://aistudio.google.com/apikey](https://aistudio.google.com/apikey) e crie uma API key.
2. Coloque-a no `.env`.
  - Deixe a URL base vazia para que o LiteLLM chame `https://generativelanguage.googleapis.com` diretamente.
  - Uma base `https://generativelanguage.googleapis.com` sem `/v1beta` retorna 404.

```text
LITELLM_MODEL=gemini/gemini-2.0-flash
LITELLM_API_KEY=sua-chave-google-ai-studio
LITELLM_API_BASE=
```

O prefixo `gemini/` é obrigatório. Um nome de modelo sem prefixo é roteado para o Vertex AI e não aceitará essa API key.
Qualquer ID atual do Gemini funciona com o mesmo prefixo, por exemplo `gemini/gemini-2.5-flash`.

---
## Cursor SDK

O Cursor não expõe um endpoint `/chat/completions` compatível com OpenAI.

Por isso, quando o provedor é o Cursor, a aplicação ignora o `completion()` do LiteLLM e envia o prompt pelo SDK (`@cursor/sdk`).
O Python chama um bridge em Node:

| Arquivo | Papel |
| --- | --- |
| `src/clients/llm/cursor.py` | Detecção, empacotamento do prompt, chamada de subprocesso, mapeamento para `CompletionResult` |
| `src/clients/llm/cursor_bridge/bridge.mjs` | Executa um turno de agente com o SDK e imprime uma linha JSON |
| `src/clients/llm/cursor_bridge/package.json` | Fixa a versão de `@cursor/sdk` |

O app usa o Cursor quando:
- o host de `LITELLM_API_BASE` é `api.cursor.com` (ex.: `https://api.cursor.com/v1`), ou
- `LITELLM_MODEL` começa com `cursor/`.

O ID do modelo enviado ao Cursor é `LITELLM_MODEL` sem o prefixo do provedor (`openai/composer-2.5` → `composer-2.5`). Liste os IDs válidos com:

```bash
curl https://api.cursor.com/v1/models -H "Authorization: Bearer $CURSOR_API_KEY"
```

---
### Setup

1. Instale o Node.js **22.13+** (exigido pelo `@cursor/sdk`).
2. Instale a dependência do bridge uma única vez:
   ```bash
   cd src/clients/llm/cursor_bridge && npm install
   ```
3. Crie uma chave de API do Cursor: [https://cursor.com/dashboard](https://cursor.com/dashboard) → **Integrations** → **API Keys**.
4. Preencha o `.env` (`LITELLM_API_KEY` é a chave do Cursor. O bridge recebe apenas via variável de ambiente do processo filho como `CURSOR_API_KEY`, nunca na CLI):

```text
LITELLM_MODEL=openai/composer-2.5      # ou cursor/composer-2.5
LITELLM_API_KEY=sua-chave-api-cursor
LITELLM_API_BASE=https://api.cursor.com/v1
# opcional
CURSOR_TIMEOUT_SECONDS=180    # por prompt; a execução é cancelada quando expira
CURSOR_NODE_PATH=node         # caminho para node.exe caso não esteja no PATH
```

### Runtime

O prompt consiste nas mensagens `system` e `user` acompanhadas de uma instrução curta para não usar ferramentas. `LITELLM_TEMPERATURE` é ignorado.

### Uso de tokens

`run.wait().usage` é mapeado para `prompt_tokens = inputTokens`, `completion_tokens = outputTokens`, `total_tokens = totalTokens`. 

Esses números alimentam `MAX_TOKEN_USAGE_PER_MONTH` normalmente. Execuções de agente adicionam **~8k tokens de entrada de overhead por chamada**, portanto a cota é consumida mais rapidamente do que em chat completions. 
- Se o SDK não informar uso, a aplicação registra uma estimativa local (tokenizador do LiteLLM ou ~4 caracteres por token).

O dimensionamento de chunks usa os helpers de tokenização do LiteLLM. 
Para IDs do Cursor que o LiteLLM não conhece, eles recorrem ao tokenizador padrão e a uma janela de entrada de 128k. 
- O LiteLLM pode imprimir um aviso "Provider List" ao consultar o modelo.

### Limitações

- Cada prompt é uma execução completa de agente (um processo Node), portanto a latência é de segundos, não milissegundos. A resposta da opção 3 do Teams e os rascunhos do pipeline são mais lentos do que com uma API de chat.
- As chamadas são síncronas para o chamador e limitadas por `CURSOR_TIMEOUT_SECONDS`. No timeout, a execução é cancelada e uma `CursorAgentError` é lançada. A opção 3 então responde "Não foi possível responder sobre o serviço: …" e o pipeline marca a execução como falha.
- Erros como chave ausente, modelo desconhecido, Node ausente ou ponte não instalada aparecem como `CursorAgentError` com uma dica de resolução.
