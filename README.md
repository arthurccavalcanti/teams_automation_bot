# Teams Bot - Pipeline de Documentação e Integração com Atlassian

> Bot do Microsoft Teams para automatizar documentação de código e fluxos de desenvolvimento

App auto-hospedado que gerencia pipelines de atualização de documentação via LLM.

![](./docs/demo_gifs/jira_bitbucket_integration.gif)

Conecta com repositórios do Bitbucket e auxilia na organização e automação de documentação técnica.

Expõe integrações de serviços do Jira/Bitbucket/Confluence via chat do Teams.
- Interação com usuário via AdaptiveCards

---
### Integração LLM

![](./docs/demo_gifs/query_service.gif)

Interface agnóstica de provedor via `litellm`

Conversas sem estado (stateless chats)

- Consome documentação do Confluence via llama-index para gerar rascunhos e tirar dúvidas
- Map reduce para limitar janela de contexto
- Observabilidade e controle de consumo de tokens por usuário

> CRUD, autenticação e configuração de usuários via API REST

---
### Estrutura de Documentação

O bot cria/edita páginas organizadas por funcionalidades (features/serviços)

![](./docs/demo_gifs/service_creation.gif)

Cada repositório do Bitbucket é vinculado a um espaço no Confluence:
- Cada espaço está vinculado a um ou mais serviços:
    - Cada serviço está vinculado a uma ou mais páginas de documentação

A estrutura dos projetos e das documentações é armazenada em páginas no próprio Confluence.

> As páginas do Confluence são a única fonte de verdade para quais documentações pertencem a quais projetos/repositórios

Durante a execução da pipeline, o usuário pode criar espaços/serviços/páginas novas e atualizar o mapeamento.

Isso permite que o mapeamento entre repositórios e documentação seja montado incrementalmente pelos próprios usuários.

Para gerar a estrutura de páginas dinamicamente, executar `deploy/scripts/setup_confluence.py`

---
### Pipeline

![](./docs/demo_gifs/pipeline.gif)

A pipeline funciona como uma máquina de estado e é vinculada a um e somente um ticket do Jira.

Usuário pode ter várias pipelines em execução simultaneamente.

```
Ticket Jira      Páginas selecionadas
    |                   |
    v                   v
Mudanças de código --> LLM 
                        |
                        |
                        v
Aprovação ---------> Rascunhos
do Usuário              |
                        |
                        v
                    Documentação
                    Confluence
                    Atualizada
```

1. Tickets concluídos no Jira são gatilhos para o envio de webhook
2. Via Bitbucket, bot analisa se a atividade está vinculado com mudanças de código integradas no(s) repositório(s)
3. Se usuário desejar, bot cria/atualiza documentação no Confluence para as mudanças
    - Bot acessa git diff e documentação existente para gerar rascunhos
    - Se aprovado, rascunho é publicado no Espaço e na página Confluence associada ao repositório/feature

---
### Detalhes de implementação

#### Armazenamento

SQLite armazena 
- dados de usuário
- consumo de token
- preferências

Redis armazena execuções da Pipeline (TTL configurável)


#### Bot

- Bot recebe mensagens via API Rest: Teams -> Azure -> Bot HTTP Endpoint
- Integração com Atlassian via clientes HTTP


**_Stack:_** 
- FastAPI e uvicorn
- botbuilder
- litellm e llama-index


---
### Setup

1. [Atlassian](docs/setup/atlassian/ATLASSIAN.md)
2. [Confluence](docs/setup/atlassian/CONFLUENCE.MD)
3. [Redis](docs/setup/REDIS.md)
4. [ngrok](docs/setup/NGROK.md) (opcional, usado para testes)
5. [LLM](docs/setup/LLM.md)
6. [Scripts de seed](docs/setup/SEED.md) (opcional)
7. [Webhook do Jira Automation](docs/setup/atlassian/JIRA.MD)
8. [Usuários iniciais e JWT](docs/setup/USERS.md)
9. [Testes locais no Teams](docs/setup/TEAMS.md#testes-locais) (opcional)
10. [Azure](docs/setup/TEAMS.md#conta-azure-entra-id-e-azure-bot)
11. [Package app do Teams (`.zip`)](docs/setup/TEAMS.md#empacotar-o-app-do-teams)
12. [Habilitar o bot no Azure e carregar o `.zip` no Teams](docs/setup/TEAMS.md#habilitar-o-bot-e-carregar-o-zip)

Antes de executar, verifique:
- Redis (se utilizado) está em execução
- ngrok (se utilizado) está em execução
- se provedor for Cursor, ir até `src/clients/llm/cursor_bridge` e rodar `npm ci`

Python 3.11+. Na raiz do projeto:

```bash
python -m venv .venv
# Windows: .venv/Scripts/activate
# macOS/Linux: source .venv/bin/activate
pip install -e .

# Iniciar processo local
uvicorn teams_automation_bot.app:app --host 0.0.0.0 --port 8083 --reload
```

---
#### _Nota sobre dependência de Cargo com LiteLLM_

O `pip` tentará compilar código-fonte usando Rust e Cargo:
- se você usa uma versão do Python que não tem wheels binários pré-compilados publicados no PyPI
- se você estiver em um SO sem uma versão do LiteLLM com um wheel pré-compilado

> Python wheels são formatos de distribuição pré-compilados para pacotes Python.
