import json
from unittest.mock import MagicMock

import pytest

from customer_support.connectors.base import ConnectorError
from customer_support.connectors.github_issues import GitHubIssuesConnector
from customer_support.connectors.linear import LinearConnector


def _http_response(payload: dict, status: int = 201):
    body = json.dumps(payload).encode("utf-8")
    response = MagicMock()
    response.read.return_value = body
    response.status = status
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def test_github_create_issue_success():
    opener = MagicMock(
        return_value=_http_response(
            {
                "number": 7,
                "html_url": "https://github.com/acme/support/issues/7",
                "node_id": "I_kw",
                "state": "open",
            }
        )
    )
    connector = GitHubIssuesConnector(
        token="tok",
        repo="acme/support",
        opener=opener,
    )
    issue = connector.create_issue(title="T", body="B", labels=["bug"])
    assert issue.external_id == "7"
    assert "issues/7" in issue.url
    opener.assert_called_once()
    request = opener.call_args[0][0]
    assert request.full_url.endswith("/repos/acme/support/issues")


def test_github_requires_token():
    connector = GitHubIssuesConnector(token="", repo="acme/support")
    with pytest.raises(ConnectorError, match="GITHUB_TOKEN"):
        connector.create_issue(title="T", body="B")


def test_linear_create_issue_success():
    opener = MagicMock(
        return_value=_http_response(
            {
                "data": {
                    "issueCreate": {
                        "success": True,
                        "issue": {
                            "id": "iss-1",
                            "identifier": "ENG-1",
                            "url": "https://linear.app/acme/issue/ENG-1",
                            "title": "T",
                        },
                    }
                }
            },
            status=200,
        )
    )
    connector = LinearConnector(
        api_key="lin_key",
        team_id="team-1",
        opener=opener,
    )
    issue = connector.create_issue(title="T", body="B")
    assert issue.external_id == "iss-1"
    assert issue.metadata["identifier"] == "ENG-1"


def test_linear_graphql_errors():
    opener = MagicMock(
        return_value=_http_response(
            {"errors": [{"message": "nope"}]},
            status=200,
        )
    )
    connector = LinearConnector(api_key="k", team_id="t", opener=opener)
    with pytest.raises(ConnectorError, match="GraphQL"):
        connector.create_issue(title="T", body="B")
