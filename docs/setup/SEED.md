# Scripts de seed

`deploy/scripts/seed_mock_atlassian.py` cria os repositórios mock no Bitbucket e as páginas de mapeamento no Confluence que a pipeline lê.

As definições ficam em `tests/seed/mock_definitions.py`.

## 1. Preencha o `.env`


```text
ATLASSIAN_BASE_URL=https://your-site.atlassian.net
ATLASSIAN_EMAIL=you@example.com
ATLASSIAN_API_TOKEN=

CONFLUENCE_MAPPING_SPACE_KEY=PROJECTSMAP
CONFLUENCE_PROJECT_MAP_PAGE_TITLE=Mapeamento de Espaços Confluence e Repositórios
CONFLUENCE_SERVICE_MAP_PAGE_TITLE_PREFIX=Mapeamento de Serviços

BITBUCKET_WORKSPACE=your-workspace
BITBUCKET_EMAIL=you@example.com
BITBUCKET_TOKEN=
```


## 2. Instalar e executar

Na raiz do projeto, com o virtualenv ativado e o `.env` configurado:

```bash
pip install -e .
python deploy/scripts/seed_mock_atlassian.py
```

| Flag | Efeito |
| --- | --- |
| `--dry-run` | Exibe as chamadas de API planejadas sem criar nada |
| `--skip-bitbucket` | Apenas Confluence |
| `--skip-confluence` | Apenas Bitbucket |
| `--no-merge-pr` | Deixa os pull requests mock abertos. O webhook do Jira só considera PRs com status `MERGED`, então o padrão é fazer merge |
| `-v` | Logs de debug |


---

Bitbucket, em `BITBUCKET_WORKSPACE` (veja `tests/seed/bitbucket_seed.py`):

| Repositório | Branch com commit em cima de `main` | Pull request |
| --- | --- | --- |
| `repo-mock-1` | `MOCK-1-upload-test` | `MOCK-1 upload test` (merged) |
| `repo-mock-demo` | `MOCK-2-demo-change` | `MOCK-2 demo change` (merged) |

A branch `main` começa com `README.md` e arquivos em `src/services/upload`, `src/services/auth` e `src/services/notifications`. A branch do pull request altera um desses arquivos. 

Se o repositório, branch ou pull request já existir, essa etapa é pulada e o script continua com o que estiver faltando. Um pull request aberto para a branch mock sofre merge, a menos que você passe `--no-merge-pr`.

Confluence (veja `tests/seed/confluence_seed.py`):

1. Espaço `PROJECTSMAP` (`CONFLUENCE_MAPPING_SPACE_KEY`), chamado “Mapeamento de Projetos”.
2. Página `Mapeamento de Espaços Confluence e Repositórios` nesse espaço. Uma linha por projeto:

   | Coluna | Exemplo |
   | --- | --- |
   | Espaço Confluence | `MOCK1` |
   | URL do Espaço | `https://<site>.atlassian.net/wiki/spaces/MOCK1` |
   | Repositório Bitbucket | slug `repo-mock-1`, URL no seu workspace |
   | Página de Mapeamento de Serviços | URL da página de mapeamento de serviços |
   | Notas | Texto livre |

4. Em cada espaço de projeto, uma página intitulada `Mapeamento de Serviços - <chave do espaço>` com uma tabela de serviços (`ID Serviço`, `Descrição`, `Título`, `Labels`, `Caminhos dos Repositórios`, `Páginas de Documentação`) e uma tabela de documentação por serviço (`ID Serviço`, `ID Página`, `Descrição`, `URL`, `Título`).

5. Páginas filhas para cada serviço mock e sua página de documentação.
   - Os IDs de serviço e de página são os IDs de conteúdo do Confluence, não 1, 2, 3.

| Espaço | Serviços |
| --- | --- |
| `MOCK1` | Serviço de Upload (`src/services/upload`), Serviço de Autenticação (`src/services/auth`) |
| `MOCKDEMO` | Serviço de Notificações (`src/services/notifications`) |

O script pula projetos cuja chave de espaço e slug de repositório já estejam no corpo da página de mapeamento de projetos. Reexecutar é seguro; ele não atualiza páginas de um projeto que já recebeu seed.

O que o pipeline espera dessas tabelas está descrito em [CONFLUENCE.MD](atlassian/CONFLUENCE.MD).

---

# Bitbucket

A configuração de conta, workspace e token está em [ATLASSIAN.md](atlassian/ATLASSIAN.md). Os repositórios mock e pull requests com merge são criados por este script, não manualmente.

## `.env`

```text
BITBUCKET_WORKSPACE=your-workspace
BITBUCKET_EMAIL=you@example.com
BITBUCKET_TOKEN=
```

- `BITBUCKET_WORKSPACE` é o slug em `https://bitbucket.org/<workspace>`.
- Chamadas à API autenticam via HTTP Basic `BITBUCKET_EMAIL:BITBUCKET_TOKEN` contra `https://api.bitbucket.org/2.0`.
- `git` com HTTPS é diferente: o usuário é o username do Bitbucket em [https://bitbucket.org/account/settings/email/](https://bitbucket.org/account/settings/) (case sensitive), e a senha é um API token com leitura/escrita no repositório. O script de seed não usa `git`.


Após um webhook do Jira informar um pull request com merge, `src/clients/bitbucket.py` chama:

- `GET /repositories/{workspace}/{repo}/pullrequests/{id}/diffstat`
- `GET /repositories/{workspace}/{repo}/pullrequests/{id}/diff`
- `GET /repositories/{workspace}` para listar slugs de repositórios
- `GET /repositories/{workspace}/{repo}/pullrequests` para pull requests abertos por autor

O webhook só mantém um pull request quando `status` é `MERGED` e `destination` é `main` ou `master`. O script de seed faz merge dos pull requests mock por esse motivo. `--no-merge-pr` os deixa abertos, e o webhook os ignorará.

Reexecutar o seed reutiliza um repositório já existente e cria apenas a branch ou pull request que ainda estiver faltando. Exclua `repo-mock-1` ou `repo-mock-demo` no workspace se precisar recriar esses commits do zero.
