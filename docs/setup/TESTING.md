## 1. Pré-requisitos

Placeholders:
```
PATH_TO_PROJECT=<CAMINHO_DO_PROJETO>
APP_ID=<MICROSOFT_APP_ID>
TENANT_ID=<MICROSOFT_APP_TENANT_ID>
ORIGINAL_EMAIL=<EMAIL_DO_TEAMS>
ALIASED_EMAIL=<EMAIL_DO_ATLASSIAN>
ATLASSIAN_SITE=https://<seu-site>.atlassian.net
NGROK_ENDPOINT=https://<seu-subdominio>.ngrok-free.dev
BITBUCKET_WORKSPACE=<seu-workspace>
YOUR_EMAIL=<EMAIL_DO_ATLASSIAN>
```

| Item | Valor |
|---|---|
| Projeto / venv | `PATH_TO_PROJECT`, `.venv` |
| `.env` | Microsoft App ID/password/tenant, `WEBHOOK_SHARED_SECRET`, `JWT_SECRET`, `FIRST_ADMIN_*`, Atlassian (token clássico) e Bitbucket configurados |
| Azure Bot | App ID `APP_ID`, tenant `TENANT_ID` |
| ngrok | domínio reservado `NGROK_ENDPOINT` |
| Redis | opcional em dev local (`USE_IN_MEMORY_RUN_STORE=true`) |
| Site Atlassian | `ATLASSIAN_SITE`, projeto Jira `SCRUM` |
| Workspace Bitbucket | `BITBUCKET_WORKSPACE` |
| LLM | Cursor: `LITELLM_API_BASE=https://api.cursor.com/v1`, `LITELLM_MODEL=openai/composer-2.5`, `LITELLM_API_KEY`=chave do Cursor. Usa o **Cursor SDK** (veja `docs/setup/LLM.md`). |
| Alias de email | Controlado por `ENABLE_EMAIL_ALIAS=true` e mapeado em `src/teams_automation_bot/email_alias.py` (`EMAIL_ALIASES`): Teams `ORIGINAL_EMAIL` → `ALIASED_EMAIL`. Aplicado ao ler o email do Teams (instalação, opções 1/2/4/5, seleção de páginas) e em `assignee_email`/`reporter_email` do webhook. |

## 2. Dados mock

| Tipo | Item | Usado por |
|---|---|---|
| Bitbucket | `repo-mock-1` PR **#1** "MOCK-1 upload test" (`MOCK-1-upload-test` → `main`, MERGED, altera `src/services/upload/asd.txt`) | pipeline |
| Bitbucket | `repo-mock-demo` PR **#1** "MOCK-2 demo change" (MERGED, `src/services/notifications/queue.md`) | pipeline |
| Bitbucket | `repo-mock-1` PR **#2** "MOCK-3 upload validation (open)" (`MOCK-3-upload-validation`, **OPEN**, criado pela conta do token) | opção 5 |
| Jira | **SCRUM-5** "[MOCK] Validar tamanho máximo no Serviço de Upload", **SCRUM-6** "[MOCK] Documentar a fila do Serviço de Notificações" (label `bot-teams-mock`, atribuído a `ATLASSIAN_EMAIL`, status "Tarefas pendentes") | opção 4, issue key do pipeline |
| Confluence | `PROJECTSMAP`: "Mapeamento de Espaços Confluence e Repositórios" | pipeline, opção 3 |
| Confluence | `MOCK1`: Serviço de Upload → API de Upload (id 622593); Serviço de Autenticação → Fluxo de login; "Mapeamento de Serviços - MOCK1" | opção 3, pipeline |
| Confluence | `MOCKDEMO`: Serviço de Notificações → Fila de notificações; "Mapeamento de Serviços - MOCKDEMO" | opção 3, pipeline |

O seed é idempotente. Tickets do Jira só são criados quando uma chave de projeto é informada:

```powershell
cd PATH_TO_PROJECT
.\.venv\Scripts\python.exe deploy\scripts\seed_mock_atlassian.py --jira-project SCRUM --dry-run
.\.venv\Scripts\python.exe deploy\scripts\seed_mock_atlassian.py --jira-project SCRUM
# flags: --skip-bitbucket --skip-confluence --skip-jira --no-merge-pr -v   (ou defina JIRA_PROJECT_KEY=SCRUM)
```

## 3. Iniciar a aplicação (run store em memória)

```powershell
cd PATH_TO_PROJECT
$logs = "$env:TEMP\bot_teams_logs"; New-Item -ItemType Directory -Force $logs | Out-Null
$env:USE_IN_MEMORY_RUN_STORE = 'true'    # variável do processo prevalece sobre o .env (load_dotenv não sobrescreve)
$env:PYTHONUNBUFFERED = '1'
Start-Process .\.venv\Scripts\python.exe -ArgumentList '-m','uvicorn','teams_automation_bot.app:app','--host','0.0.0.0','--port','8083' `
  -RedirectStandardOutput "$logs\app.out.log" -RedirectStandardError "$logs\app.err.log" -WindowStyle Hidden -PassThru

# aguarde ~20 s
Invoke-WebRequest http://127.0.0.1:8083/health -UseBasicParsing     # 200 {"status":"ok"}
```

- **Execuções ficam em memória:** são compartilhadas entre webhook, mensagens do Teams e `/automation_runs`, e perdidas ao reiniciar.
- **Usuários/cadastros ficam em disco** no SQLite `pipeline_bot.db`.
- **Logs:** `%TEMP%\bot_teams_logs\app.err.log`.


## 4. ngrok + endpoint de mensagens do Azure

```powershell
Start-Process ngrok -ArgumentList 'http','--url=NGROK_ENDPOINT','8083','--log',"$env:TEMP\bot_teams_logs\ngrok.log" -WindowStyle Hidden -PassThru
Invoke-RestMethod http://127.0.0.1:4040/api/tunnels | % tunnels | select public_url
```

O **Messaging endpoint** do Azure Bot deve ser `NGROK_ENDPOINT/api/messages`. 
Verifique em Azure Portal → Bot → **Settings** → **Configuration**, e então use **Test in Web Chat**.

```powershell
$u='NGROK_ENDPOINT'
Invoke-WebRequest "$u/health" -UseBasicParsing                          # 200
Invoke-WebRequest "$u/api/messages" -Method Head -UseBasicParsing       # 200
Invoke-WebRequest "$u/api/messages" -Method Post -ContentType 'application/json' -Body '{"type":"message"}' -UseBasicParsing
#   -> 401 {"detail":"Não autorizado"}   (JWT do Bot Framework ausente ou inválido)
```

Uma mensagem real do Teams aparece no log como `Recebendo mensagem do bot do Teams` e em http://127.0.0.1:4040 como `POST /api/messages 201`.


## 5. Testes no Teams

### 5.0 Instalação
`.\.venv\Scripts\python.exe deploy\scripts\build_teams_app.py` gera `dist\teams-app.zip` (`botId` = App ID).
Em seguida, acesse Teams → **Apps** → **Manage your apps** → **Upload a custom app** → `dist\teams-app.zip` → **Add**.

> Como alternativa, use Azure Portal → Bot → **Channels** → **Microsoft Teams** → **Open in Teams**.

Na instalação, o bot registra seu email.

| Envio | Resposta esperada |
|---|---|
| `1` (logo após instalar) | "Você já está cadastrado para receber notificações da pipeline." |
| `2` | "Você foi descadastrado para receber notificações da pipeline." |
| `2` | "Você já está descadastrado para receber notificações da pipeline." |
| `1` | "Você foi cadastrado para receber notificações da pipeline." (**permaneça cadastrado para a seção 6**) |
| `3` | "Listando serviços..." e um card de serviços (Serviço de Upload / Autenticação / Notificações). Escolha **Serviço de Upload** → confirme → resposta do LLM via Cursor (espere ~5–15 s por chamada; documentos grandes são divididos em várias chamadas). |
| `4` | "Buscando seus tickets ativos no Jira..." e "**Seus tickets ativos:** • SCRUM-6 – [MOCK] Documentar a fila … (Status: Tarefas pendentes) • SCRUM-5 – [MOCK] Validar tamanho máximo …". Quando o email do Teams difere do Atlassian, exige `ENABLE_EMAIL_ALIAS=true`. |
| `5` | "Buscando seus Pull Requests abertos no Bitbucket…" e "**Seus Pull Requests abertos:** • **[repo-mock-1]** MOCK-3 upload validation (open)". Também depende do alias quando os emails diferem. |

Observação: quando `ENABLE_EMAIL_ALIAS=true` é ativado, os cadastros ficam salvos no endereço de alias. Uma linha salva anteriormente no email corporativo fica órfã. Após reiniciar com store em memória, envie `1` uma vez (ou reinstale) para cadastrar novamente.


## 6. Pipeline: `POST /webhooks/jira`

Requisitos:
- Header `X-Webhook-Secret` (inválido → 401).
- Pelo menos um PR com `status: MERGED` e `destination: main|master`.
- `assignee_email`/`reporter_email` deve estar cadastrado.
  - Use `YOUR_EMAIL` (o que o Jira envia). 
  - Com `ENABLE_EMAIL_ALIAS=true`, o email corporativo também funciona por apontar para o mesmo alias. Caso contrário retorna `{"run": null}`.

```powershell
# Execute a partir da pasta do projeto. Carrega o segredo do .env
$secret = ((Get-Content .env | Where-Object { $_ -match '^\s*WEBHOOK_SHARED_SECRET\s*=' } | Select-Object -First 1) -replace '^\s*WEBHOOK_SHARED_SECRET\s*=\s*','').Trim().Trim('"').Trim("'")
$me = 'YOUR_EMAIL'
$body = @{
  issue_key='SCRUM-5'; issue_id='SCRUM-5'
  issue_url='ATLASSIAN_SITE/browse/SCRUM-5'
  summary='[MOCK] Validar tamanho máximo no Serviço de Upload'; description='Mock'
  status='Done'; priority='Medium'; project_key='SCRUM'
  assignee_email=$me; reporter_email=$me; updated_by=$me
  pullRequests=@(@{ id='#1'; status='MERGED'; destination='main'; source='MOCK-1-upload-test'
                    repo='repo-mock-1'; author='YOUR_EMAIL'; title='MOCK-1 upload test' })
} | ConvertTo-Json -Depth 5

Invoke-RestMethod http://127.0.0.1:8083/webhooks/jira -Method Post `
  -ContentType 'application/json; charset=utf-8' `
  -Headers @{ 'X-Webhook-Secret' = $secret } `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

Envie sempre o corpo como bytes UTF-8. Uma string simples no Windows PowerShell 5.1 corrompe acentos como `máximo`.

A etapa de rascunho chama o Cursor uma vez por chunk/página, levando alguns segundos. 
Rascunhos e aprovação publicam **apenas no seu site Confluence configurado**, além de um comentário em SCRUM-5. 
Para MOCK-2 use `repo-mock-demo` / `MOCK-2-demo-change` / `#1` com SCRUM-6.


## 7. Rotas HTTP administrativas

```powershell
$B='http://127.0.0.1:8083'
$tok = (Invoke-RestMethod "$B/token" -Method Post -ContentType 'application/x-www-form-urlencoded' `
        -Body @{ username='<FIRST_ADMIN_EMAIL>'; password='<FIRST_ADMIN_PASSWORD>' }).access_token
$H = @{ Authorization = "Bearer $tok" }      # expira após 30 min

Invoke-RestMethod "$B/users" -Headers $H                                    # apenas admin
Invoke-RestMethod "$B/register" -Method Post -Headers $H -ContentType 'application/json' `
  -Body '{"username":"tester@example.com","password":"<8+ chars>"}'        # apenas admin
Invoke-RestMethod "$B/users/tester@example.com" -Method Patch -Headers $H -ContentType 'application/json' -Body '{"is_admin":false}'
Invoke-RestMethod "$B/users/tester@example.com/reset-password" -Method Post -Headers $H -ContentType 'application/json' -Body '{"password":"<8+ chars>"}'
Invoke-RestMethod "$B/admin/set_admin?email=<email>&is_admin=true" -Method Post -Headers $H

Invoke-RestMethod "$B/automation_runs" -Headers $H
Invoke-RestMethod "$B/automation_runs/<run_id>" -Headers $H
Invoke-RestMethod "$B/users/<email>/usage/2026-11" -Headers $H            # admin, ou o próprio usuário
Invoke-RestMethod "$B/users/tester@example.com" -Method Delete -Headers $H
```

curl: `curl -X POST $B/token -d "username=<email>&password=<pwd>"`, depois `curl -H "Authorization: Bearer <jwt>" ...`.
