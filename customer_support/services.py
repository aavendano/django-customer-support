"""Domain services — all side-effects (events, automations) live here."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from customer_support import conf
from customer_support.automations import run_rules_for_case
from customer_support.connectors import GitHubIssuesConnector, LinearConnector
from customer_support.models import (
    AutomationRule,
    SupportCase,
    SupportEvent,
    SupportMessage,
)


class ChatDisabledError(Exception):
    """Raised when chat/messages are disabled via settings."""


def create_case(
    *,
    title: str,
    description: str = "",
    tenant_key: str,
    actor: str,
    case_type: str = SupportCase.CaseType.SUPPORT,
    priority: str = SupportCase.Priority.MEDIUM,
    status: str = SupportCase.Status.NEW,
    assignee: str = "",
    metadata: dict[str, Any] | None = None,
    run_automations: bool = True,
    github_connector: GitHubIssuesConnector | None = None,
    linear_connector: LinearConnector | None = None,
) -> SupportCase:
    """Create a SupportCase, emit created event, optionally fire on_case_create rules.

    Automations run *after* the case row is saved (never inside Model.save).
    """
    with transaction.atomic():
        case = SupportCase.objects.create(
            title=title,
            description=description,
            tenant_key=tenant_key,
            actor=actor,
            case_type=case_type,
            priority=priority,
            status=status,
            assignee=assignee or "",
            metadata=metadata or {},
        )
        SupportEvent.objects.create(
            case=case,
            event_type=SupportEvent.EventType.CREATED,
            actor=actor,
            payload={
                "status": case.status,
                "priority": case.priority,
                "case_type": case.case_type,
            },
        )
    if run_automations:
        run_rules_for_case(
            case,
            trigger=AutomationRule.Trigger.ON_CASE_CREATE,
            github_connector=github_connector,
            linear_connector=linear_connector,
        )
    return case


def update_case_status(
    case: SupportCase,
    *,
    new_status: str,
    changed_by: str,
    run_automations: bool = True,
    github_connector: GitHubIssuesConnector | None = None,
    linear_connector: LinearConnector | None = None,
) -> SupportCase:
    """Change status and append SupportEvent (no side-effects in Model.save)."""
    old_status = case.status
    if old_status == new_status:
        return case
    with transaction.atomic():
        case.status = new_status
        case.save(update_fields=["status", "updated_at"])
        SupportEvent.objects.create(
            case=case,
            event_type=SupportEvent.EventType.STATUS_CHANGED,
            actor=changed_by,
            payload={"old_status": old_status, "new_status": new_status},
        )
    if run_automations:
        run_rules_for_case(
            case,
            trigger=AutomationRule.Trigger.ON_STATUS_CHANGE,
            github_connector=github_connector,
            linear_connector=linear_connector,
        )
    return case


@transaction.atomic
def assign_case(
    case: SupportCase,
    *,
    assignee: str,
    changed_by: str,
) -> SupportCase:
    old = case.assignee
    case.assignee = assignee
    case.save(update_fields=["assignee", "updated_at"])
    SupportEvent.objects.create(
        case=case,
        event_type=SupportEvent.EventType.ASSIGNED,
        actor=changed_by,
        payload={"old_assignee": old, "new_assignee": assignee},
    )
    return case


@transaction.atomic
def add_message(
    case: SupportCase,
    *,
    actor: str,
    body: str,
    is_internal: bool = False,
) -> SupportMessage:
    if not conf.chat_enabled():
        raise ChatDisabledError("CUSTOMER_SUPPORT_CHAT_ENABLED is False")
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
    return message


def take_case(case: SupportCase, *, actor: str) -> SupportCase:
    """Minimal workflow: assign to actor and move NEW → UNDER_REVIEW."""
    case = assign_case(case, assignee=actor, changed_by=actor)
    if case.status == SupportCase.Status.NEW:
        case = update_case_status(
            case,
            new_status=SupportCase.Status.UNDER_REVIEW,
            changed_by=actor,
        )
    return case


def quick_close(
    case: SupportCase,
    *,
    changed_by: str,
    status: str = SupportCase.Status.COMPLETED,
) -> SupportCase:
    return update_case_status(case, new_status=status, changed_by=changed_by)
