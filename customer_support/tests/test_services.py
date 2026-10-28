import pytest

from customer_support.models import (
    AutomationRule,
    AutomationRun,
    ExternalRef,
    SupportCase,
    SupportEvent,
    SupportMessage,
)
from customer_support.services import (
    add_message,
    create_case,
    take_case,
    update_case_status,
)


@pytest.mark.django_db(transaction=True)
def test_create_case_emits_created_event():
    case = create_case(
        title="Broken widget",
        description="It snaps",
        tenant_key="kv",
        actor="alice",
        run_automations=False,
    )
    assert case.pk
    assert case.status == SupportCase.Status.NEW
    events = list(case.events.all())
    assert len(events) == 1
    assert events[0].event_type == SupportEvent.EventType.CREATED
    assert events[0].actor == "alice"


@pytest.mark.django_db(transaction=True)
def test_update_status_writes_event_not_via_save_side_effect():
    case = create_case(
        title="X",
        tenant_key="kv",
        actor="bob",
        run_automations=False,
    )
    update_case_status(
        case,
        new_status=SupportCase.Status.UNDER_REVIEW,
        changed_by="bob",
        run_automations=False,
    )
    status_events = case.events.filter(
        event_type=SupportEvent.EventType.STATUS_CHANGED
    )
    assert status_events.count() == 1
    payload = status_events.get().payload
    assert payload["old_status"] == SupportCase.Status.NEW
    assert payload["new_status"] == SupportCase.Status.UNDER_REVIEW


@pytest.mark.django_db(transaction=True)
def test_add_message_and_take_case():
    case = create_case(
        title="Help",
        tenant_key="kv",
        actor="carol",
        run_automations=False,
    )
    msg = add_message(case, actor="carol", body="More info", is_internal=False)
    assert isinstance(msg, SupportMessage)
    assert case.messages.count() == 1

    case = take_case(case, actor="dave")
    assert case.assignee == "dave"
    assert case.status == SupportCase.Status.UNDER_REVIEW


class _FakeGitHub:
    provider = "github"

    def create_issue(self, *, title, body, labels=None, repo=None, **kwargs):
        from customer_support.connectors.base import ExternalIssue

        return ExternalIssue(
            provider="github",
            external_id="42",
            url="https://github.com/acme/support/issues/42",
            metadata={"repo": repo or "acme/support"},
        )


@pytest.mark.django_db(transaction=True)
def test_on_case_create_runs_github_automation():
    AutomationRule.objects.create(
        name="Mirror to GitHub",
        trigger=AutomationRule.Trigger.ON_CASE_CREATE,
        action_type=AutomationRule.ActionType.CREATE_GITHUB_ISSUE,
        config={"repo": "acme/support"},
        is_active=True,
    )
    case = create_case(
        title="Ship it",
        description="Please",
        tenant_key="kv",
        actor="eve",
        run_automations=True,
        github_connector=_FakeGitHub(),
    )
    assert ExternalRef.objects.filter(
        case=case, provider=ExternalRef.Provider.GITHUB, external_id="42"
    ).exists()
    run = AutomationRun.objects.get(case=case)
    assert run.status == AutomationRun.Status.SUCCEEDED
