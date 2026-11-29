from __future__ import annotations

from dataclasses import dataclass, field

@dataclass
class MergedPullRequest:
    id: int
    titulo: str
    autor: str
    branch_origem: str
    branch_destino: str
    repo: str

@dataclass
class ChangedPath:
    old_path: str
    new_path: str
    type: str

@dataclass
class MudancasGit:
    pr: MergedPullRequest
    changed_paths: list[ChangedPath] = field(default_factory=list)
    diff_unificado: str = ""
    repo_url: str = ""
