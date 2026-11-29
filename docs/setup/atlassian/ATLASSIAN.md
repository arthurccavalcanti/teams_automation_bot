# Atlassian

## 1. Criar conta Atlassian (se você ainda não tiver uma)

1. Abra [https://www.atlassian.com/try/cloud/signup](https://www.atlassian.com/try/cloud/signup).
2. Escolha **Jira** como primeiro produto.
3. Informe o endereço de email que o bot usará como `ATLASSIAN_EMAIL`.
   - O Bitbucket pode usar outro email (`BITBUCKET_EMAIL`).
   - Jira e Confluence devem compartilhar este site Atlassian e este token.
4. Escolha um nome de site. A URL do site será `https://<site>.atlassian.net`.
   - Salve esse valor, sem barra no final, em `ATLASSIAN_BASE_URL`.

```text
ATLASSIAN_BASE_URL=https://your-site.atlassian.net
ATLASSIAN_EMAIL=you@example.com
```

O Jira é criado junto com o site. Confirme que você consegue abrir `https://<site>.atlassian.net/jira`.


## 2. Adicionar Confluence e Bitbucket (se você ainda não tiver)

Adicionar Confluence no mesmo site:

1. Abra [https://www.atlassian.com/software/confluence/free](https://www.atlassian.com/software/confluence/free) e selecione o site que você acabou de criar.
2. Abra `https://<site>.atlassian.net/wiki` e entre com `ATLASSIAN_EMAIL`.
3. Confirme que a página inicial do wiki carrega para esse mesmo email.
   - `ATLASSIAN_API_TOKEN` deve ser criado enquanto autenticado como `ATLASSIAN_EMAIL`.
   - `BITBUCKET_EMAIL` pode ser outro endereço.

Adicionar Bitbucket:

Preencha `BITBUCKET_EMAIL` e `BITBUCKET_TOKEN` para a conta do Bitbucket:

1. Abra [https://bitbucket.org](https://bitbucket.org) e entre com a conta do Bitbucket (`BITBUCKET_EMAIL`).
2. Crie ou selecione um workspace.
   - Salve o slug do workspace (segmento de caminho em `https://bitbucket.org/<workspace>`) em `BITBUCKET_WORKSPACE`.
3. Confirme o slug em **Workspace settings**: `https://bitbucket.org/<workspace>/workspace/settings/`.

```text
BITBUCKET_WORKSPACE=your-workspace
BITBUCKET_EMAIL=you@example.com
```

- `BITBUCKET_EMAIL` é o email da conta Atlassian.
  - O cliente do Bitbucket envia esse email como usuário de autenticação Basic junto com o API token.
  - Não é o username do Bitbucket exibido em **Personal settings → Account settings** (esse username serve apenas para `git` sobre HTTPS).

Vincule esse workspace do Bitbucket ao site do Jira:
- O bot lê repositórios com `BITBUCKET_TOKEN`, mas o Jira Automation ainda carrega pull requests pelo painel de desenvolvimento do Jira (`/rest/dev-status/...`).
- Essa chamada usa `ATLASSIAN_API_TOKEN` e só funciona após vincular os produtos:

1. No Bitbucket, abra **Workspace settings → Jira** (ou **Atlassian integrations**).
2. Conecte o site do Jira `https://<site>.atlassian.net`.
   - Se as contas forem diferentes, um administrador de ambos os lados precisa aprovar o vínculo.
3. No Jira, após criar um repositório, abra o painel de desenvolvimento de uma issue e confirme que o Bitbucket aparece listado.


## 3. Token de API para Jira e Confluence

O bot chama diretamente as URLs do site:

- Jira: `https://<site>.atlassian.net/rest/api/3`
- Confluence: `https://<site>.atlassian.net/wiki/rest/api`

Essas URLs aceitam um **API token clássico** (sem escopos) com autenticação HTTP Basic (`email:token`).

> Um token com escopos de Jira ou Confluence funciona apenas com `https://api.atlassian.com/ex/...`.

Crie o token clássico:
1. Abra [https://id.atlassian.com/manage-profile/security/api-tokens](https://id.atlassian.com/manage-profile/security/api-tokens).
2. Selecione **Create API token** (sem escopos) e crie-o.
3. Copie o token para `ATLASSIAN_API_TOKEN`.

A conta deve ter permissão para criar espaços no Confluence e editar páginas.


## 4. Token de API para Bitbucket

App passwords do Bitbucket foram descontinuadas. Chamadas ao Bitbucket exigem um **API token with scopes** do Bitbucket.

Crie um segundo token:
1. Na mesma página [API tokens](https://id.atlassian.com/manage-profile/security/api-tokens), selecione **Create API token with scopes**.
2. Dê um nome (por exemplo `bot-teams-bitbucket`) e defina uma validade (1–365 dias).
3. Selecione o app **Bitbucket**.
4. Selecione estes escopos. O Bitbucket não inclui leitura automaticamente ao marcar escrita, então marque cada um:

   | Escopo | Motivo |
   | --- | --- |
   | `read:repository:bitbucket` | Listar repositórios, ler código-fonte, verificar se um repositório existe |
   | `write:repository:bitbucket` | O seed faz commit de arquivos em `main` e na branch do pull request |
   | `admin:repository:bitbucket` | O seed cria os repositórios |
   | `read:pullrequest:bitbucket` | Diff, diffstat e pull requests abertos |
   | `write:pullrequest:bitbucket` | O seed abre e faz merge dos pull requests mock |

5. Copie o token para `BITBUCKET_TOKEN`.

Referência: [Bitbucket API token permissions](https://support.atlassian.com/bitbucket-cloud/docs/api-token-permissions/).
