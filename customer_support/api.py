"""DRF serializers and viewsets for SupportCase / SupportMessage."""

from __future__ import annotations

from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from customer_support import conf
from customer_support.models import (
    ExternalRef,
    SupportCase,
    SupportEvent,
    SupportMessage,
)
from customer_support.services import (
    ChatDisabledError,
    add_message,
    create_case,
    quick_close,
    take_case,
    update_case_status,
)


class ExternalRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExternalRef
        fields = (
            "id",
            "provider",
            "external_id",
            "url",
            "metadata",
            "created_at",
        )
        read_only_fields = fields


class SupportMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportMessage
        fields = (
            "id",
            "case",
            "actor",
            "body",
            "is_internal",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class SupportEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportEvent
        fields = (
            "id",
            "event_type",
            "actor",
            "payload",
            "created_at",
        )
        read_only_fields = fields


class SupportCaseSerializer(serializers.ModelSerializer):
    external_refs = ExternalRefSerializer(many=True, read_only=True)
    messages = SupportMessageSerializer(many=True, read_only=True)

    class Meta:
        model = SupportCase
        fields = (
            "id",
            "title",
            "description",
            "case_type",
            "priority",
            "status",
            "tenant_key",
            "actor",
            "assignee",
            "metadata",
            "created_at",
            "updated_at",
            "external_refs",
            "messages",
        )
        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
            "external_refs",
            "messages",
        )


class SupportCaseCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    case_type = serializers.ChoiceField(
        choices=SupportCase.CaseType.choices,
        required=False,
        default=SupportCase.CaseType.SUPPORT,
    )
    priority = serializers.ChoiceField(
        choices=SupportCase.Priority.choices,
        required=False,
        default=SupportCase.Priority.MEDIUM,
    )
    tenant_key = serializers.CharField(max_length=128)
    actor = serializers.CharField(max_length=128)
    assignee = serializers.CharField(max_length=128, required=False, allow_blank=True)
    metadata = serializers.DictField(required=False, default=dict)


class SupportMessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField()
    actor = serializers.CharField(max_length=128)
    is_internal = serializers.BooleanField(required=False, default=False)


class StatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SupportCase.Status.choices)
    changed_by = serializers.CharField(max_length=128)


class ActorSerializer(serializers.Serializer):
    actor = serializers.CharField(max_length=128)


class SupportCaseViewSet(viewsets.ModelViewSet):
    """REST surface for cases. Auth is host-provided (IsAuthenticated default)."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options", "patch"]

    def get_queryset(self):
        qs = SupportCase.objects.prefetch_related(
            "external_refs", "messages", "events"
        )
        tenant = self.request.query_params.get("tenant_key")
        actor = self.request.query_params.get("actor")
        status_filter = self.request.query_params.get("status")
        if tenant:
            qs = qs.filter(tenant_key=tenant)
        if actor:
            qs = qs.filter(actor=actor)
        if status_filter:
            qs = qs.filter(status=status_filter)
        # Staff see all (within filters); non-staff limited to own actor unless
        # tenant_key query is the host's responsibility to scope.
        user = self.request.user
        if not getattr(user, "is_staff", False):
            own = getattr(user, "username", None) or str(getattr(user, "pk", ""))
            if not actor:
                qs = qs.filter(actor=own)
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return SupportCaseCreateSerializer
        return SupportCaseSerializer

    def create(self, request, *args, **kwargs):
        ser = SupportCaseCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        case = create_case(
            title=data["title"],
            description=data.get("description", ""),
            tenant_key=data["tenant_key"],
            actor=data["actor"],
            case_type=data.get("case_type", SupportCase.CaseType.SUPPORT),
            priority=data.get("priority", SupportCase.Priority.MEDIUM),
            assignee=data.get("assignee", ""),
            metadata=data.get("metadata") or {},
        )
        out = SupportCaseSerializer(case, context={"request": request})
        return Response(out.data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        case = self.get_object()
        allowed = {"title", "description", "priority", "case_type", "metadata", "assignee"}
        for key in allowed:
            if key in request.data:
                setattr(case, key, request.data[key])
        case.save()
        return Response(SupportCaseSerializer(case).data)

    @action(detail=True, methods=["post"])
    def messages(self, request, pk=None):
        if not conf.chat_enabled():
            return Response(
                {"detail": "Chat is disabled."},
                status=status.HTTP_403_FORBIDDEN,
            )
        case = self.get_object()
        ser = SupportMessageCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            message = add_message(
                case,
                actor=ser.validated_data["actor"],
                body=ser.validated_data["body"],
                is_internal=ser.validated_data.get("is_internal", False),
            )
        except ChatDisabledError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            SupportMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def events(self, request, pk=None):
        case = self.get_object()
        events = case.events.all()
        return Response(SupportEventSerializer(events, many=True).data)

    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        case = self.get_object()
        ser = StatusUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        case = update_case_status(
            case,
            new_status=ser.validated_data["status"],
            changed_by=ser.validated_data["changed_by"],
        )
        return Response(SupportCaseSerializer(case).data)

    @action(detail=True, methods=["post"])
    def take(self, request, pk=None):
        case = self.get_object()
        ser = ActorSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        case = take_case(case, actor=ser.validated_data["actor"])
        return Response(SupportCaseSerializer(case).data)

    @action(detail=True, methods=["post"], url_path="quick-close")
    def quick_close_action(self, request, pk=None):
        case = self.get_object()
        ser = ActorSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        case = quick_close(case, changed_by=ser.validated_data["actor"])
        return Response(SupportCaseSerializer(case).data)


class SupportMessageViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = SupportMessageSerializer

    def get_queryset(self):
        qs = SupportMessage.objects.select_related("case")
        case_id = self.request.query_params.get("case")
        include_internal = self.request.query_params.get("include_internal")
        if case_id:
            qs = qs.filter(case_id=case_id)
        if include_internal not in ("1", "true", "True"):
            if not getattr(self.request.user, "is_staff", False):
                qs = qs.filter(is_internal=False)
        return qs
