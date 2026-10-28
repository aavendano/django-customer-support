"""GitHub Issues connector (REST API v3)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from customer_support import conf
from customer_support.connectors.base import ConnectorError, ExternalIssue


class GitHubIssuesConnector:
    provider = "github"
    api_base = "https://api.github.com"

    def __init__(
        self,
        *,
        token: str | None = None,
        repo: str | None = None,
        opener=None,
    ):
        self.token = token if token is not None else conf.github_token()
        self.repo = repo if repo is not None else conf.github_default_repo()
        self._opener = opener or urllib.request.urlopen

    def create_issue(
        self,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
        repo: str | None = None,
        **kwargs: Any,
    ) -> ExternalIssue:
        target_repo = repo or self.repo
        if not self.token:
            raise ConnectorError("CUSTOMER_SUPPORT_GITHUB_TOKEN is not configured")
        if not target_repo or "/" not in target_repo:
            raise ConnectorError(
                "GitHub repo must be 'owner/name' "
                "(CUSTOMER_SUPPORT_DEFAULT_GITHUB_REPO or rule config)"
            )

        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels

        url = f"{self.api_base}/repos/{target_repo}/issues"
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "User-Agent": "django-customer-support",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with self._opener(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
                status = getattr(response, "status", 201)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ConnectorError(f"GitHub API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise ConnectorError(f"GitHub API network error: {exc}") from exc

        if status >= 400:
            raise ConnectorError(f"GitHub API HTTP {status}: {raw}")

        try:
            result = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConnectorError("GitHub API returned invalid JSON") from exc

        number = result.get("number")
        html_url = result.get("html_url") or ""
        if number is None:
            raise ConnectorError("GitHub API response missing issue number")

        return ExternalIssue(
            provider=self.provider,
            external_id=str(number),
            url=html_url,
            metadata={
                "repo": target_repo,
                "node_id": result.get("node_id"),
                "state": result.get("state"),
            },
        )
