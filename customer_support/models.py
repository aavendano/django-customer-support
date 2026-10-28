"""Domain models mapped from kv/support_tickets concepts (no AUTH_USER_MODEL FK)."""

from django.db import models
from django.utils import timezone


class SupportCase(models.Model):
    """Host-agnostic support case (kv Ticket analogue)."""

    class CaseType(models.TextChoices):
        BUG = "BUG", "Bug"
        FEATURE = "FEATURE", "Feature"
        SUGGESTION = "SUGGESTION", "Suggestion"
        SUPPORT = "SUPPORT", "Support"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        NEW = "NEW", "New"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        APPROVED = "APPROVED", "Approved"
        IN_DEVELOPMENT = "IN_DEVELOPMENT", "In Development"
        COMPLETED = "COMPLETED", "Completed"
        REJECTED = "REJECTED", "Rejected"
        NEEDS_INFO = "NEEDS_INFO", "Needs Info"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    case_type = models.CharField(
        max_length=20,
        choices=CaseType.choices,
        default=CaseType.SUPPORT,
    )
    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
    )
    # Opaque host identifiers — no FK to AUTH_USER_MODEL in the package.
    tenant_key = models.CharField(max_length=128, db_index=True)
    actor = models.CharField(max_length=128, db_index=True, help_text="Submitter actor id")
    assignee = models.CharField(max_length=128, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant_key", "status"]),
            models.Index(fields=["tenant_key", "actor"]),
        ]

    def __str__(self):
        return f"#{self.pk} {self.title}"


class SupportMessage(models.Model):
    """Case message / comment (kv TicketComment analogue)."""

    case = models.ForeignKey(
        SupportCase,
        related_name="messages",
        on_delete=models.CASCADE,
    )
    actor = models.CharField(max_length=128, db_index=True)
    body = models.TextField()
    is_internal = models.BooleanField(
        default=False,
        help_text="Internal notes are hidden from customer-facing surfaces.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        kind = "internal" if self.is_internal else "public"
        return f"{kind} message by {self.actor} on #{self.case_id}"


class SupportEvent(models.Model):
    """Append-only event log (kv TicketHistory generalised)."""

    class EventType(models.TextChoices):
        STATUS_CHANGED = "status_changed", "Status changed"
        CREATED = "created", "Created"
        MESSAGE_ADDED = "message_added", "Message added"
        AUTOMATION = "automation", "Automation"
        CONNECTOR = "connector", "Connector"
        ASSIGNED = "assigned", "Assigned"
        OTHER = "other", "Other"

    case = models.ForeignKey(
        SupportCase,
        related_name="events",
        on_delete=models.CASCADE,
    )
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    actor = models.CharField(max_length=128, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.case_id} {self.event_type} @ {self.created_at}"


class ExternalRef(models.Model):
    """Link from a case to an external tracker issue."""

    class Provider(models.TextChoices):
        GITHUB = "github", "GitHub"
        LINEAR = "linear", "Linear"
        OTHER = "other", "Other"

    case = models.ForeignKey(
        SupportCase,
        related_name="external_refs",
        on_delete=models.CASCADE,
    )
    provider = models.CharField(max_length=32, choices=Provider.choices)
    external_id = models.CharField(max_length=128)
    url = models.URLField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("case", "provider", "external_id")]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider}:{self.external_id} → #{self.case_id}"


class AutomationRule(models.Model):
    """Declarative automation fired by services (not Model.save)."""

    class Trigger(models.TextChoices):
        ON_CASE_CREATE = "on_case_create", "On case create"
        ON_STATUS_CHANGE = "on_status_change", "On status change"

    class ActionType(models.TextChoices):
        CREATE_GITHUB_ISSUE = "create_github_issue", "Create GitHub issue"
        CREATE_LINEAR_ISSUE = "create_linear_issue", "Create Linear issue"
        POST_CASE_MESSAGE = "post_case_message", "Post case message"

    name = models.CharField(max_length=128)
    trigger = models.CharField(max_length=32, choices=Trigger.choices)
    action_type = models.CharField(max_length=32, choices=ActionType.choices)
    config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Action config (repo, team_id, message body template, …).",
    )
    is_active = models.BooleanField(default=True)
    tenant_key = models.CharField(
        max_length=128,
        blank=True,
        help_text="If set, only runs for cases with this tenant_key.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.trigger} → {self.action_type})"


class AutomationRun(models.Model):
    """Record of one automation step execution."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    rule = models.ForeignKey(
        AutomationRule,
        related_name="runs",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    case = models.ForeignKey(
        SupportCase,
        related_name="automation_runs",
        on_delete=models.CASCADE,
    )
    action_type = models.CharField(max_length=32)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    result = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"run#{self.pk} {self.action_type} [{self.status}]"

    def mark_finished(self, *, status: str, result=None, error: str = ""):
        self.status = status
        if result is not None:
            self.result = result
        self.error = error
        self.finished_at = timezone.now()
        self.save(
            update_fields=["status", "result", "error", "finished_at"]
        )
