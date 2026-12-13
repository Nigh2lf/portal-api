from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseModelViewSet
from core.classes.permission import CustomPermissionClass
from core.models import RejectedSubmission
from core.modules.rejected_submission.serializer import (
    RejectedSubmissionDetailSerializer,
    RejectedSubmissionListSerializer,
)


class RejectedSubmissionViewSet(BaseModelViewSet):
    view_name = "rejected_submission"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]
    http_method_names = ["get", "head", "options"]
    serializer_class = RejectedSubmissionDetailSerializer
    search_fields = ["name", "email", "phone", "message", "ip_address"]
    filterset_fields = {
        "portal": ["exact"],
        "form": ["exact"],
        "reason": ["exact"],
        "ip_address": ["exact"],
        "created_at": ["gte", "lte"],
    }
    ordering_fields = ["created_at", "email", "reason", "form"]
    ordering = ("-created_at",)

    def get_serializer_class(self):
        if self.action == "list":
            return RejectedSubmissionListSerializer
        return RejectedSubmissionDetailSerializer

    def get_queryset(self):
        return RejectedSubmission.objects.select_related("portal")
