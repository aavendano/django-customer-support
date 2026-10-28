"""Runtime settings for customer_support (read from Django settings)."""

from django.conf import settings


def get_setting(name: str, default=None):
    return getattr(settings, name, default)


def github_token() -> str:
    return get_setting("CUSTOMER_SUPPORT_GITHUB_TOKEN", "") or ""


def github_default_repo() -> str:
    return get_setting("CUSTOMER_SUPPORT_DEFAULT_GITHUB_REPO", "") or ""


def linear_api_key() -> str:
    return get_setting("CUSTOMER_SUPPORT_LINEAR_API_KEY", "") or ""


def linear_team_id() -> str:
    return get_setting("CUSTOMER_SUPPORT_LINEAR_TEAM_ID", "") or ""


def chat_enabled() -> bool:
    return bool(get_setting("CUSTOMER_SUPPORT_CHAT_ENABLED", True))
