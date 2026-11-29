# Webhook do Jira

Gere um segredo compartilhado e coloque o mesmo valor no `.env` e no header da automação:

```text
WEBHOOK_SHARED_SECRET=substitua-por-uma-string-aleatoria-longa
```

A aplicação compara o header `X-Webhook-Secret` com esse valor.

O host público é a URL do ngrok em testes e a URL real do serviço em produção.

## Regra de automação (Automation rule)

Para cada projeto do Jira:

1. **Project settings → Automation → Create rule**.
2. **Trigger:** **Issue transitioned**. Exemplo: de *In Progress* para *Done*.
3. **Action: Send web request** (GET nos detalhes de desenvolvimento, que incluem os pull requests do Bitbucket).
   - Marque **Delay execution of subsequent rule actions until we've received a response for this web request**.
   - Method: `GET`
   - URL:

     ```text
     https://<site>.atlassian.net/rest/dev-status/1.0/issue/detail?issueId={{issue.id}}&applicationType=bitbucket&dataType=pullrequest
     ```

   - Headers:
     - `Accept`: `application/json`
     - `Authorization`: `{{base64Encode("you@example.com:YOUR_ATLASSIAN_API_TOKEN")}}` (token clássico de [ATLASSIAN.md](ATLASSIAN.md))

   O Bitbucket já deve estar conectado a este site do Jira; caso contrário `detail` virá vazio.

4. **Action: Send web request** (POST para este serviço).
   - Method: `POST`
   - URL: `https://<public-host>/webhooks/jira`
   - Headers:
     - `Content-Type`: `application/json`
     - `X-Webhook-Secret`: o mesmo valor de `WEBHOOK_SHARED_SECRET`
     - Apenas em testes atrás do ngrok gratuito: `ngrok-skip-browser-warning`: `true`
   - Body (**Custom data**):

```json
{
  "issue_key": "{{issue.key}}",
  "issue_id": "{{issue.id}}",
  "issue_url": "{{issue.url}}",
  "summary": "{{issue.summary.jsonEncode}}",
  "description": "{{issue.description.jsonEncode}}",
  "status": "{{issue.status.name}}",
  "priority": "{{issue.priority.name}}",
  "reporter_email": "{{issue.reporter.emailAddress}}",
  "assignee_email": "{{issue.assignee.emailAddress}}",
  "project_key": "{{project.key}}",
  "updated_by": "{{initiator.displayName}}",
  "pullRequests": [
    {{#webhookResponse.body.detail}}
      {{#pullRequests}}
      {
        "id": "{{id}}",
        "title": "{{name}}",
        "author": "{{author.name}}",
        "source": "{{source.branch}}",
        "destination": "{{destination.branch}}",
        "status": "{{status}}",
        "repo": "{{repositoryName}}"
      }{{^last}},{{/last}}
      {{/pullRequests}}
    {{/webhookResponse.body.detail}}
  ]
}
```

`issue_key` e `issue_id` são obrigatórios.
Pelo menos um entre `assignee_email` ou `reporter_email` é obrigatório.
Esse endereço deve corresponder a um usuário do Teams cadastrado para notificações do pipeline ([USERS.md](../USERS.md)).

Pull requests são ignorados a menos que `status` seja `MERGED` e `destination` seja `main` ou `master`.
`repo` deve ser o slug do repositório Bitbucket (`repo-mock-1`, não o workspace).

5. Nomeie a regra e ative-a (**Turn it on**).
Transicione um ticket de teste para **Done** e confirme que o log da aplicação exibe `POST /webhooks/jira`.
