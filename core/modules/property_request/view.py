from functools import partial

from django.db import transaction
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseModelViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.classes.soft_delete_view import SoftDeletedScopeMixin
from core.models import PropertyRequest
from core.modules.property_request.serializer import (
    PropertyRequestDetailSerializer,
    PropertyRequestListSerializer,
    PropertyRequestSendToPartnersSerializer,
)
from core.modules.property_request.service import partner_groups
from core.services.dispatch_log import dispatch_after_commit
from core.services.portal_emails import send_property_request_to_partners
from core.services.property_requests import partner_candidates


class PropertyRequestViewSet(SoftDeletedScopeMixin, BaseModelViewSet):
    view_name = "property_request"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]
    http_method_names = ["get", "post", "delete", "head", "options"]
    serializer_class = PropertyRequestDetailSerializer
    search_fields = ["name", "email", "phone", "message"]
    filterset_fields = {
        "portal": ["exact"],
        "advertiser": ["exact"],
        "purpose": ["exact"],
        "property_type": ["exact"],
        "city": ["exact"],
        "neighborhood": ["exact"],
        "is_partner_broadcast": ["exact"],
        "created_at": ["gte", "lte"],
    }
    ordering_fields = ["name", "email", "purpose", "created_at"]
    ordering = ("-created_at",)

    def get_serializer_class(self):
        if self.action == "list":
            return PropertyRequestListSerializer
        return PropertyRequestDetailSerializer

    def get_queryset(self):
        return self.scope_deleted(
            PropertyRequest.objects.select_related(
                "portal", "advertiser", "property_type", "city", "neighborhood", "deleted_by"
            )
        )

    def create(self, request, *args, **kwargs):
        # A encomenda nasce no site; POST aqui só existe para o repasse aos parceiros.
        raise MethodNotAllowed("POST")

    @action(detail=True, methods=["get"], url_path="partners")
    def partners(self, request, pk=None):
        """
        Anunciantes que podem receber a encomenda, agrupados pela cidade do portal

        Returns:
            envelope com `{groups[], sent_count}` (ver docs/index.md)
        """
        return envelope_success(data=partner_groups(self.get_object()))

    @action(detail=True, methods=["post"], url_path="send-to-partners")
    @transaction.atomic
    def send_to_partners(self, request, pk=None):
        """
        Repassa a encomenda aos anunciantes escolhidos, em segundo plano (`advertisers[]`)

        Só recebe quem ainda está apto (publicado, "recebe encomendas" e e-mail real).
        Reenviar a quem já recebeu é permitido. Cada envio aparece em Disparos.

        Returns:
            envelope com `{queued, skipped}`
        """
        property_request = self.get_object()
        serializer = PropertyRequestSendToPartnersSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        chosen_ids = set(serializer.validated_data["advertisers"])
        queued = list(partner_candidates().filter(pk__in=chosen_ids).values_list("pk", flat=True))
        skipped = len(chosen_ids) - len(queued)
        if queued:
            PropertyRequest.objects.filter(pk=property_request.pk).update(is_partner_broadcast=True)
            dispatch_after_commit(
                partial(send_property_request_to_partners, advertiser_ids=queued), property_request.pk
            )
        message = f"Encomenda na fila de envio para {len(queued)} anunciante(s)."
        if skipped:
            message += f" {skipped} não estão mais aptos e ficaram de fora."
        return envelope_success(data={"queued": len(queued), "skipped": skipped}, message=message)
