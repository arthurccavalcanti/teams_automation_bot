from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class MockDocPage:
    titulo: str
    descricao: str
    corpo: str


@dataclass(frozen=True)
class MockService:
    titulo: str
    descricao: str
    labels: list[str]
    repository_paths: list[str]
    paginas: list[MockDocPage] = field(default_factory=list)


@dataclass(frozen=True)
class MockProject:
    chave_espaco: str
    nome_espaco: str
    descricao_espaco: str
    repo_slug: str
    notas: str
    servicos: list[MockService]
    pr_branch: str
    pr_title: str


@dataclass(frozen=True)
class MockOpenPullRequest:
    """PR que o seed mantém ABERTO para testar a opção 5 do bot."""

    repo_slug: str
    branch: str
    title: str
    files: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class MockJiraIssue:
    """Ticket Jira atribuído à conta do token para testar a opção 4 do bot."""

    summary: str
    description: str
    issue_type: str = "Task"


MOCK_PROJECTS: list[MockProject] = [
    MockProject(
        chave_espaco="MOCK1",
        nome_espaco="Mock 1",
        descricao_espaco="Espaço Confluence de demonstração (1)",
        repo_slug="repo-mock-1",
        notas="Projeto mock 1 para testes da pipeline",
        pr_branch="MOCK-1-upload-test",
        pr_title="MOCK-1 upload test",
        servicos=[
            MockService(
                titulo="Serviço de Upload",
                descricao="Upload de arquivos para armazenamento",
                labels=["upload", "api"],
                repository_paths=["src/services/upload"],
                paginas=[
                    MockDocPage(
                        titulo="API de Upload",
                        descricao="Contrato HTTP do upload",
                        corpo="Documentação inicial do endpoint de upload.",
                    ),
                ],
            ),
            MockService(
                titulo="Serviço de Autenticação",
                descricao="Login e tokens",
                labels=["auth", "security"],
                repository_paths=["src/services/auth"],
                paginas=[
                    MockDocPage(
                        titulo="Fluxo de login",
                        descricao="OAuth e sessão",
                        corpo="Documentação inicial do fluxo de autenticação.",
                    ),
                ],
            ),
        ],
    ),
    MockProject(
        chave_espaco="MOCKDEMO",
        nome_espaco="Mock Demo",
        descricao_espaco="Segundo espaço mock para mapeamentos",
        repo_slug="repo-mock-demo",
        notas="Projeto mock DEMO",
        pr_branch="MOCK-2-demo-change",
        pr_title="MOCK-2 demo change",
        servicos=[
            MockService(
                titulo="Serviço de Notificações",
                descricao="Envio de e-mail e push",
                labels=["notifications"],
                repository_paths=["src/services/notifications"],
                paginas=[
                    MockDocPage(
                        titulo="Fila de notificações",
                        descricao="Processamento assíncrono",
                        corpo="Documentação da fila de notificações.",
                    ),
                ],
            ),
        ],
    ),
]


def initial_repo_files() -> dict[str, str]:
    return {
        "README.md": "# Repositório mock\n\nGerado por `seed_mock_atlassian.py`.\n",
        "src/services/upload/asd.txt": "texto inicial upload\n",
        "src/services/auth/login.md": "# Login\n\nFluxo inicial.\n",
        "src/services/notifications/queue.md": "# Fila\n\nEstado inicial.\n",
    }


def pr_branch_files(project: MockProject) -> dict[str, str]:
    if project.chave_espaco == "MOCK1":
        return {
            "src/services/upload/asd.txt": "texto adicionado\n",
        }
    return {
        "src/services/notifications/queue.md": "# Fila\n\nAlteração mock na fila.\n",
    }


MOCK_OPEN_PULL_REQUESTS: list[MockOpenPullRequest] = [
    MockOpenPullRequest(
        repo_slug="repo-mock-1",
        branch="MOCK-3-upload-validation",
        title="MOCK-3 upload validation (open)",
        files=(
            (
                "src/services/upload/validation.md",
                "# Validação de upload\n\nLimite de tamanho e tipos permitidos (mock aberto).\n",
            ),
        ),
    ),
]

# Label usada para localizar (e não duplicar) os tickets criados pelo seed.
MOCK_JIRA_LABEL = "bot-teams-mock"

MOCK_JIRA_ISSUES: list[MockJiraIssue] = [
    MockJiraIssue(
        summary="[MOCK] Validar tamanho máximo no Serviço de Upload",
        description="Ticket mock criado por seed_mock_atlassian.py para testar a opção 4 do bot.",
    ),
    MockJiraIssue(
        summary="[MOCK] Documentar a fila do Serviço de Notificações",
        description="Ticket mock criado por seed_mock_atlassian.py para testar a opção 4 do bot.",
    ),
]
