from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

from dacite import Config, from_dict

from models.bitbucket import MergedPullRequest

@dataclass
class JiraTicket:
    issue_id: str
    issue_key: str
    issue_url: str

    summary: str
    description: str
    status: str
    priority: str
    
    reporter_email: str
    assignee_email: str
    project_key: str
    updated_by: str
    pull_requests: list[MergedPullRequest]

    @classmethod
    def from_storage_dict(cls, data: dict[str, Any]) -> JiraTicket:
        return from_dict(
            cls,
            data,
            config=Config(cast=[JiraTicket]),
        )

    def to_storage_dict(self) -> dict[str, Any]:
        stored = asdict(self)
        stored["status"] = str(self.status)
        return stored