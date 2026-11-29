# Confluence

```text
CONFLUENCE_MAPPING_SPACE_KEY=PROJECTSMAP
CONFLUENCE_PROJECT_MAP_PAGE_TITLE=Mapeamento de Espaços Confluence e Repositórios
CONFLUENCE_SERVICE_MAP_PAGE_TITLE_PREFIX=Mapeamento de Serviços
```

O título do mapeamento de serviços de um espaço é `{CONFLUENCE_SERVICE_MAP_PAGE_TITLE_PREFIX} - {chave do espaço}`, por exemplo `Mapeamento de Serviços - MYPROJECT`.

Para criar automaticamente essa estrutura inicial no Confluence, execute:

```bash
python deploy/scripts/setup_confluence.py
```

Para também criar o espaço de um projeto, sua página vazia de mapeamento de serviços e registrá-lo na página de mapeamento de espaços:

```bash
python deploy/scripts/setup_confluence.py --space MYPROJECT --space-name "Meu Projeto" --repo meu-repo
```

## Mapeamento de projetos (`PROJECTSMAP`)

Uma página, intitulada `CONFLUENCE_PROJECT_MAP_PAGE_TITLE`, com uma tabela:

| Coluna | Conteúdo |
| --- | --- |
| Espaço Confluence | Chave do espaço no Confluence |
| URL do Espaço | `https://<site>.atlassian.net/wiki/spaces/<key>` |
| Repositório Bitbucket | Slug do repositório ou `https://bitbucket.org/<workspace>/<slug>` |
| Página de Mapeamento de Serviços | URL do Confluence que contém `/pages/{pageId}/` |
| Notas | Texto livre |

`pagina_mapeamento_servicos` deve ser uma URL do Confluence cujo ID da página possa ser lido a partir de `/pages/{id}/`.

## Mapeamento de serviços (uma página por espaço de projeto)

Tabela de serviços:

| Coluna | Conteúdo |
| --- | --- |
| ID Serviço | ID da página do serviço no Confluence |
| Descrição | Descrição do serviço |
| Título | Título do serviço |
| Labels | Labels separadas por vírgula |
| Caminhos dos Repositórios | Caminhos no repositório Bitbucket, por exemplo `src/services/upload` |
| Páginas de Documentação | Links para as páginas de documentação |

Abaixo dessa tabela, uma tabela de documentação por serviço:

| Coluna | Conteúdo |
| --- | --- |
| ID Serviço | Mesmo ID da linha do serviço |
| ID Página | ID da página no Confluence |
| Descrição | Descrição curta |
| URL | URL da página |
| Título | Título da página |
