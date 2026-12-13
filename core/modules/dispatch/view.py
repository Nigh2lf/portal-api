from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseModelViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.models import Dispatch
from core.modules.dispatch.serializer import DispatchDetailSerializer, DispatchListSerializer
from core.modules.dispatch.service import resend_dispatch


class DispatchViewSet(BaseModelViewSet):
    view_name = "dispatch"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]
    http_method_names = ["get", "post", "head", "options"]
    serializer_class = DispatchDetailSerializer
    search_fields = ["recipient", "recipient_name", "subject", "provider_message_id"]
    filterset_fields = {
        "channel": ["exact"],
        "kind": ["exact"],
        "status": ["exact"],
        "portal": ["exact"],
        "advertiser": ["exact"],
        "source_type": ["exact"],
        "source_id": ["exact"],
        "delivery_event": ["exact"],
        "created_at": ["gte", "lte"],
    }
    ordering_fields = ["created_at", "sent_at", "status", "kind", "recipient"]
    ordering = ("-created_at",)

    def get_serializer_class(self):
        if self.action == "list":
            return DispatchListSerializer
        return DispatchDetailSerializer

    def get_queryset(self):
        queryset = Dispatch.objects.select_related("portal", "advertiser")
        if self.action == "list":
            return queryset
        return queryset.select_related("updated_by")

    def create(self, request, *args, **kwargs):
        """Disparos nascem dos envios do sistema; não há criação pela API."""
        raise MethodNotAllowed("POST")

    @action(detail=True, methods=["post"], url_path="resend")
    def resend(self, request, pk=None):
        """
        Refaz o envio (e-mail ou CRM) desta linha

        Returns:
            envelope com o disparo atualizado; 400 se o tipo não permite reenvio ou a origem sumiu
        """
        dispatch = resend_dispatch(self.get_object(), request.user)
        message = "Reenviado." if dispatch.status == Dispatch.Status.SENT else "O reenvio falhou; veja a resposta do provedor."
        return envelope_success(data=DispatchDetailSerializer(dispatch).data, message=message)
