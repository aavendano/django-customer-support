import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from customer_support.models import SupportCase


@pytest.fixture
def user(db):
    User = get_user_model()
    return User.objects.create_user(username="apiuser", password="pass")


@pytest.fixture
def staff_user(db):
    User = get_user_model()
    return User.objects.create_user(
        username="staff", password="pass", is_staff=True
    )


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db(transaction=True)
def test_create_and_list_cases(api):
    response = api.post(
        "/customer-support/api/cases/",
        {
            "title": "API case",
            "description": "via REST",
            "tenant_key": "kv",
            "actor": "apiuser",
            "priority": "HIGH",
        },
        format="json",
    )
    assert response.status_code == 201, response.content
    data = response.json()
    assert data["title"] == "API case"
    assert data["tenant_key"] == "kv"

    listed = api.get("/customer-support/api/cases/?tenant_key=kv")
    assert listed.status_code == 200
    results = listed.json()
    # DRF may paginate or return a bare list
    items = results["results"] if isinstance(results, dict) and "results" in results else results
    assert len(items) >= 1


@pytest.mark.django_db(transaction=True)
def test_add_message_and_set_status(api):
    case = SupportCase.objects.create(
        title="M",
        description="",
        tenant_key="kv",
        actor="apiuser",
    )
    msg = api.post(
        f"/customer-support/api/cases/{case.pk}/messages/",
        {"actor": "apiuser", "body": "hello", "is_internal": False},
        format="json",
    )
    assert msg.status_code == 201, msg.content

    status_resp = api.post(
        f"/customer-support/api/cases/{case.pk}/set-status/",
        {"status": "UNDER_REVIEW", "changed_by": "apiuser"},
        format="json",
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "UNDER_REVIEW"


@pytest.mark.django_db
def test_unauthenticated_rejected():
    client = APIClient()
    response = client.get("/customer-support/api/cases/")
    assert response.status_code in (401, 403)
