"""Connector protocol for external issue trackers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ConnectorError(Exception):
    """Raised when an external connector fails."""


@dataclass
class ExternalIssue:
    provider: str
    external_id: str
    url: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class IssueConnector(Protocol):
    provider: str

    def create_issue(
        self,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
        **kwargs: Any,
    ) -> ExternalIssue: ...
