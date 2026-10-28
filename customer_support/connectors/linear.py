"""Linear connector (GraphQL API)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from customer_support import conf
from customer_support.connectors.base import ConnectorError, ExternalIssue

ISSUE_CREATE_MUTATION = """
mutation IssueCreate($input: IssueCreateInput!) {
  issueCreate(input: $input) {
    success
    issue {
      id
      identifier
      url
      title
    }
  }
}
""".strip()


class LinearConnector:
    provider = "linear"
    api_url = "https://api.linear.app/graphql"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        team_id: str | None = None,
        opener=None,
    ):
        self.api_key = api_key if api_key is not None else conf.linear_api_key()
        self.team_id = team_id if team_id is not None else conf.linear_team_id()
        self._opener = opener or urllib.request.urlopen

    def create_issue(
        self,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
        team_id: str | None = None,
        **kwargs: Any,
    ) -> ExternalIssue:
        target_team = team_id or self.team_id
        if not self.api_key:
            raise ConnectorError("CUSTOMER_SUPPORT_LINEAR_API_KEY is not configured")
        if not target_team:
            raise ConnectorError(
                "Linear team id required "
                "(CUSTOMER_SUPPORT_LINEAR_TEAM_ID or rule config)"
            )

        issue_input: dict[str, Any] = {
            "teamId": target_team,
            "title": title,
            "description": body,
        }
        # Label IDs only — names are host-specific; pass via kwargs if known.
        label_ids = kwargs.get("label_ids")
        if label_ids:
            issue_input["labelIds"] = list(label_ids)

        payload = {
            "query": ISSUE_CREATE_MUTATION,
            "variables": {"input": issue_input},
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.api_url,
            data=data,
            method="POST",
            headers={
                "Authorization": self.api_key,
                "Content-Type": "application/json",
                "User-Agent": "django-customer-support",
            },
        )
        try:
            with self._opener(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ConnectorError(f"Linear API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise ConnectorError(f"Linear API network error: {exc}") from exc

        if status >= 400:
            raise ConnectorError(f"Linear API HTTP {status}: {raw}")

        try:
            result = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConnectorError("Linear API returned invalid JSON") from exc

        if result.get("errors"):
            raise ConnectorError(f"Linear GraphQL errors: {result['errors']}")

        create = (result.get("data") or {}).get("issueCreate") or {}
        if not create.get("success"):
            raise ConnectorError(f"Linear issueCreate failed: {create}")

        issue = create.get("issue") or {}
        issue_id = issue.get("id")
        if not issue_id:
            raise ConnectorError("Linear response missing issue id")

        return ExternalIssue(
            provider=self.provider,
            external_id=str(issue_id),
            url=issue.get("url") or "",
            metadata={
                "identifier": issue.get("identifier"),
                "team_id": target_team,
                "title": issue.get("title"),
                "labels_ignored": labels or [],
            },
        )
