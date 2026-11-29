# Usuários e JWT

As rotas administrativas HTTP usam um JWT assinado com `JWT_SECRET`.

## 1. Definir secret e primeiro administrador

```text
JWT_SECRET=substitua-por-uma-string-aleatoria-longa
FIRST_ADMIN_EMAIL=admin@example.com
FIRST_ADMIN_PASSWORD=change-me-8chars
```

Na inicialização, `SQLiteConversationStore` cria esse usuário como admin caso o email ainda não exista em `user_references`.
- O email é usado tanto como `username` quanto como `email`.
- Alterar `FIRST_ADMIN_PASSWORD` posteriormente não atualiza um registro já existente.

Use uma senha compatível com o hash do bcrypt (até 72 bytes).

---
## 2. Obter um token

Inicie a aplicação e obtenha um token (expira após 30 minutos (`HS256`))

```bash
curl -s -X POST http://localhost:8083/token \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=admin@example.com&password=change-me-8chars"
```

Resposta:
```json
{"access_token":"<jwt>","token_type":"bearer"}
```

Envie como `Authorization: Bearer <jwt>` nas rotas administrativas (`/users`, `/automation_runs`, `/admin/set_admin`, `/register`, redefinição de senha, atualização e remoção de usuário).

`GET /users/{email}/usage/{billing_month}` (uso mensal de tokens de LLM, `billing_month` = `YYYY-MM`) também exige um bearer token: 
- administradores podem consultar qualquer usuário; demais usuários apenas o próprio email/username (403 caso contrário).

---
## 3. Adicionar mais usuários

`POST /register` cria um usuário não admin. 
É exclusivo para administradores:
- envie um bearer token de administrador (401 sem token, 403 para não administradores):

```bash
curl -s -X POST http://localhost:8083/register \
  -H "Authorization: Bearer <jwt>" \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"person@example.com\",\"password\":\"another-password\"}"
```

Um administrador pode promovê-lo:

```bash
curl -s -X POST "http://localhost:8083/admin/set_admin?email=person@example.com&is_admin=true" \
  -H "Authorization: Bearer <jwt>"
```

Redefinir uma senha (administrador):

```bash
curl -s -X POST http://localhost:8083/users/person@example.com/reset-password \
  -H "Authorization: Bearer <jwt>" \
  -H "Content-Type: application/json" \
  -d "{\"password\":\"new-password\"}"
```

---
## 4. Opt-in no Teams para o pipeline

O webhook do Jira consulta `assignee_email`, depois `reporter_email`, e ignora a execução caso esse email não esteja cadastrado para notificações (`is_cadastrado_pipeline`).

1. A pessoa abre um chat com o bot no Teams.
2. Ela envia `1` para se cadastrar, ou `2` para se descadastrar.
3. O email retornado pelo Teams para esse membro deve ser o mesmo endereço enviado pelo Jira em `assignee_email` ou `reporter_email` (a menos que `ENABLE_EMAIL_ALIAS=true` esteja habilitado para testes).

Comandos administrativos do bot usam o mesmo email verificado contra a flag `is_admin` nessa linha do banco.
Um usuário criado apenas via chat do Teams não possui senha até que exista também via `FIRST_ADMIN_*` ou `/register`.
