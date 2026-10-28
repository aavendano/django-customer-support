from django.contrib import admin

from customer_support.models import (
    AutomationRule,
    AutomationRun,
    ExternalRef,
    SupportCase,
    SupportEvent,
    SupportMessage,
)


class SupportMessageInline(admin.TabularInline):
    model = SupportMessage
    extra = 0
    readonly_fields = ("created_at",)


class SupportEventInline(admin.TabularInline):
    model = SupportEvent
    extra = 0
    readonly_fields = ("event_type", "actor", "payload", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class ExternalRefInline(admin.TabularInline):
    model = ExternalRef
    extra = 0
    readonly_fields = ("provider", "external_id", "url", "metadata", "created_at")


@admin.register(SupportCase)
class SupportCaseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "tenant_key",
        "actor",
        "status",
        "priority",
        "case_type",
        "assignee",
        "created_at",
    )
    list_filter = ("status", "priority", "case_type", "tenant_key")
    search_fields = ("title", "description", "actor", "tenant_key", "assignee")
    readonly_fields = ("created_at", "updated_at")
    inlines = [SupportMessageInline, ExternalRefInline, SupportEventInline]


@admin.register(SupportMessage)
class SupportMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "case", "actor", "is_internal", "created_at")
    list_filter = ("is_internal",)
    search_fields = ("body", "actor")


@admin.register(SupportEvent)
class SupportEventAdmin(admin.ModelAdmin):
    list_display = ("id", "case", "event_type", "actor", "created_at")
    list_filter = ("event_type",)
    readonly_fields = ("case", "event_type", "actor", "payload", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ExternalRef)
class ExternalRefAdmin(admin.ModelAdmin):
    list_display = ("id", "case", "provider", "external_id", "url", "created_at")
    list_filter = ("provider",)


@admin.register(AutomationRule)
class AutomationRuleAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "trigger",
        "action_type",
        "is_active",
        "tenant_key",
        "created_at",
    )
    list_filter = ("trigger", "action_type", "is_active")


@admin.register(AutomationRun)
class AutomationRunAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "case",
        "action_type",
        "status",
        "rule",
        "created_at",
        "finished_at",
    )
    list_filter = ("status", "action_type")
    readonly_fields = (
        "rule",
        "case",
        "action_type",
        "status",
        "result",
        "error",
        "created_at",
        "finished_at",
    )
