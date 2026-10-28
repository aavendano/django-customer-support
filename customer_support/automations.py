"""Automation runners — side-effects live here, never in Model.save()."""

from __future__ import annotations

import logging
from typing import Any

from django.db import transaction

from customer_support.connectors import (
    ConnectorError,
    GitHubIssuesConnector,
    LinearConnector,
)
from customer_support.models import (
    AutomationRule,
    AutomationRun,
    ExternalRef,
    SupportCase,
    SupportEvent,
    SupportMessage,
)

logger = logging.getLogger(__name__)


def _render_template(template: str, case: SupportCase) -> str:
    return (
        template.replace("{{title}}", case.title)
        .replace("{{description}}", case.description)
        .replace("{{case_id}}", str(case.pk or ""))
        .replace("{{tenant_key}}", case.tenant_key)
        .replace("{{actor}}", case.actor)
        .replace("{{priority}}", case.priority)
        .replace("{{status}}", case.status)
        .replace("{{case_type}}", case.case_type)
    )


def _default_issue_body(case: SupportCase) -> str:
    return (
        f"**Support case #{case.pk}**\n\n"
        f"- Tenant: `{case.tenant_key}`\n"
        f"- Actor: `{case.actor}`\n"
        f"- Type: {case.case_type}\n"
        f"- Priority: {case.priority}\n\n"
        f"{case.description}"
    )


def run_rules_for_case(
    case: SupportCase,
    *,
    trigger: str,
    github_connector: GitHubIssuesConnector | None = None,
    linear_connector: LinearConnector | None = None,
) -> list[AutomationRun]:
    """Execute active AutomationRules matching trigger/tenant for a case."""
    qs = AutomationRule.objects.filter(is_active=True, trigger=trigger)
    rules = [
        rule
        for rule in qs
        if not rule.tenant_key or rule.tenant_key == case.tenant_key
    ]
    runs: list[AutomationRun] = []
    for rule in rules:
        runs.append(
            execute_rule(
                rule,
                case,
                github_connector=github_connector,
                linear_connector=linear_connector,
            )
        )
    return runs


def execute_rule(
    rule: AutomationRule,
    case: SupportCase,
    *,
    github_connector: GitHubIssuesConnector | None = None,
    linear_connector: LinearConnector | None = None,
) -> AutomationRun:
    run = AutomationRun.objects.create(
        rule=rule,
        case=case,
        action_type=rule.action_type,
        status=AutomationRun.Status.RUNNING,
    )
    config = rule.config or {}
    try:
        if rule.action_type == AutomationRule.ActionType.CREATE_GITHUB_ISSUE:
            result = _action_create_github_issue(
                case, config, connector=github_connector
            )
        elif rule.action_type == AutomationRule.ActionType.CREATE_LINEAR_ISSUE:
            result = _action_create_linear_issue(
                case, config, connector=linear_connector
            )
        elif rule.action_type == AutomationRule.ActionType.POST_CASE_MESSAGE:
            result = _action_post_case_message(case, config)
        else:
            run.mark_finished(
                status=AutomationRun.Status.SKIPPED,
                result={"reason": f"unknown action_type {rule.action_type}"},
            )
            return run

        run.mark_finished(status=AutomationRun.Status.SUCCEEDED, result=result)
        SupportEvent.objects.create(
            case=case,
            event_type=SupportEvent.EventType.AUTOMATION,
            actor="system",
            payload={
                "rule_id": rule.pk,
                "action_type": rule.action_type,
                "run_id": run.pk,
                "result": result,
            },
        )
    except ConnectorError as exc:
        logger.warning("Automation connector error: %s", exc)
        run.mark_finished(status=AutomationRun.Status.FAILED, error=str(exc))
        SupportEvent.objects.create(
            case=case,
            event_type=SupportEvent.EventType.AUTOMATION,
            actor="system",
            payload={
                "rule_id": rule.pk,
                "action_type": rule.action_type,
                "run_id": run.pk,
                "error": str(exc),
            },
        )
    except Exception as exc:  # noqa: BLE001 — record failure, do not crash caller
        logger.exception("Automation unexpected error")
        run.mark_finished(status=AutomationRun.Status.FAILED, error=str(exc))
    return run


def _action_create_github_issue(
    case: SupportCase,
    config: dict[str, Any],
    *,
    connector: GitHubIssuesConnector | None,
) -> dict[str, Any]:
    connector = connector or GitHubIssuesConnector(repo=config.get("repo"))
    title_tpl = config.get("title_template") or "[Support] {{title}}"
    body_tpl = config.get("body_template")
    title = _render_template(title_tpl, case)
    body = (
        _render_template(body_tpl, case) if body_tpl else _default_issue_body(case)
    )
    labels = config.get("labels") or []
    issue = connector.create_issue(
        title=title,
        body=body,
        labels=list(labels) if labels else None,
        repo=config.get("repo"),
    )
    with transaction.atomic():
        ExternalRef.objects.update_or_create(
            case=case,
            provider=ExternalRef.Provider.GITHUB,
            external_id=issue.external_id,
            defaults={"url": issue.url, "metadata": issue.metadata},
        )
        SupportEvent.objects.create(
            case=case,
            event_type=SupportEvent.EventType.CONNECTOR,
            actor="system",
            payload={
                "provider": issue.provider,
                "external_id": issue.external_id,
                "url": issue.url,
            },
        )
    return {
        "provider": issue.provider,
        "external_id": issue.external_id,
        "url": issue.url,
        "metadata": issue.metadata,
    }


def _action_create_linear_issue(
    case: SupportCase,
    config: dict[str, Any],
    *,
    connector: LinearConnector | None,
) -> dict[str, Any]:
    connector = connector or LinearConnector(team_id=config.get("team_id"))
    title_tpl = config.get("title_template") or "[Support] {{title}}"
    body_tpl = config.get("body_template")
    title = _render_template(title_tpl, case)
    body = (
        _render_template(body_tpl, case) if body_tpl else _default_issue_body(case)
    )
    issue = connector.create_issue(
        title=title,
        body=body,
        team_id=config.get("team_id"),
        label_ids=config.get("label_ids"),
    )
    with transaction.atomic():
        ExternalRef.objects.update_or_create(
            case=case,
            provider=ExternalRef.Provider.LINEAR,
            external_id=issue.external_id,
            defaults={"url": issue.url, "metadata": issue.metadata},
        )
        SupportEvent.objects.create(
            case=case,
            event_type=SupportEvent.EventType.CONNECTOR,
            actor="system",
            payload={
                "provider": issue.provider,
                "external_id": issue.external_id,
                "url": issue.url,
            },
        )
    return {
        "provider": issue.provider,
        "external_id": issue.external_id,
        "url": issue.url,
        "metadata": issue.metadata,
    }


def _action_post_case_message(
    case: SupportCase, config: dict[str, Any]
) -> dict[str, Any]:
    template = config.get("body_template") or "Case #{{case_id}} created."
    body = _render_template(template, case)
    is_internal = bool(config.get("is_internal", True))
    actor = config.get("actor") or "system"
    message = SupportMessage.objects.create(
        case=case,
        actor=actor,
        body=body,
        is_internal=is_internal,
    )
    SupportEvent.objects.create(
        case=case,
        event_type=SupportEvent.EventType.MESSAGE_ADDED,
        actor=actor,
        payload={"message_id": message.pk, "is_internal": is_internal},
    )
    return {"message_id": message.pk, "is_internal": is_internal}
