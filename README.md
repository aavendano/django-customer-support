# django-customer-support

Reusable Django app for **customer support cases**, messages, append-only events,
and connector automations (GitHub Issues + Linear).

Import name: `customer_support`. Pip name: `django-customer-support`.

## Domain map from `kv/support_tickets`

| `support_tickets` | `customer_support` | Notes |
|---|---|---|
| `Ticket` + Type/Priority/Status | `SupportCase` + enums | `tenant_key` + `actor` strings (no `AUTH_USER_MODEL` FK) |
| `TicketComment` + `is_internal` | `SupportMessage` + `is_internal` | Chat optional via `CUSTOMER_SUPPORT_CHAT_ENABLED` |
| `TicketHistory` (status) | `SupportEvent` append-only | Any event (status, automation, connector) |
| `_changed_by` before `save()` | `changed_by` in services | **No side-effects in `Model.save`** |
| Celery email on status | `AutomationRun` typed steps | Host may still send email |
| Take / quick-close | Service + API actions | Minimal workflow in package |

## Install

```bash
pip install "django-customer-support @ git+https://github.com/aavendano/django-customer-support.git@<sha>"
# or path pin for local pilot:
# pip install -e /path/to/django-customer-support
```

```python
INSTALLED_APPS = [
    # ...
    "customer_support",
]

# urls.py
path("customer-support/", include("customer_support.urls")),
```

```bash
python manage.py migrate customer_support
```

## Settings

| Setting | Purpose |
|---|---|
| `CUSTOMER_SUPPORT_GITHUB_TOKEN` | GitHub PAT / fine-grained token |
| `CUSTOMER_SUPPORT_DEFAULT_GITHUB_REPO` | `owner/name` |
| `CUSTOMER_SUPPORT_LINEAR_API_KEY` | Linear API key |
| `CUSTOMER_SUPPORT_LINEAR_TEAM_ID` | Default Linear team UUID |
| `CUSTOMER_SUPPORT_CHAT_ENABLED` | Enable `SupportMessage` API (default `True`) |

## Automations

Create `AutomationRule` rows (Admin or fixtures) with trigger `on_case_create`
and action `create_github_issue`, `create_linear_issue`, or `post_case_message`.

Rules run from `customer_support.services.create_case` / `update_case_status`,
never from `Model.save`.

## API (auth = host session / DRF)

- `GET/POST /customer-support/api/cases/`
- `POST /customer-support/api/cases/{id}/messages/`
- `POST /customer-support/api/cases/{id}/set-status/`
- `POST /customer-support/api/cases/{id}/take/`
- `POST /customer-support/api/cases/{id}/quick-close/`
- `GET /customer-support/api/cases/{id}/events/`

## Develop / test

```bash
pip install -e ".[dev]"
pytest
```

## Consumers

- **KV pilot** (`aavendano/kv`, branch `feature/customer-support-pilot`): Admin + API smoke; leaves `support_tickets` untouched.
- **CMS** (`shopify-django-md-cms`): later — not wired in v1.
