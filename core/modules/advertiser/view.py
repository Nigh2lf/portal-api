from django.db.models import Count, IntegerField, OuterRef, Subquery
from django.db.models.functions import Coalesce
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseModelViewSet
from core.classes.exception_handler import envelope_success
from core.classes.lookup_options import LookupOptionsMixin
from core.classes.permission import CustomPermissionClass
from core.models import Advertiser, Property
from core.modules.advertiser.filters import AdvertiserFilter, with_import_status
from core.modules.advertiser.serializer import (
    AdvertiserDetailSerializer,
    AdvertiserListSerializer,
    AdvertiserSerializer,
)
from core.modules.advertiser.service import AdvertiserService


class AdvertiserViewSet(LookupOptionsMixin, BaseModelViewSet):
    view_name = "advertiser"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]
    serializer_class = AdvertiserSerializer
    search_fields = ["name", "slug", "email", "document", "contact_name"]
    filterset_class = AdvertiserFilter
    ordering_fields = [
        "name",
        "slug",
        "type",
        "email",
        "is_published",
        "created_at",
        "xml_import_status",
        "last_run_status",
        "last_run_at",
    ]
    ordering = ("name",)

    def get_serializer_class(self):
        if self.action == "list":
            return AdvertiserListSerializer
        if self.action == "retrieve":
            return AdvertiserDetailSerializer
        return AdvertiserSerializer

    def get_queryset(self):
        totals = (
            Property.objects.filter(advertiser=OuterRef("pk"), deleted_at__isnull=True)
            .order_by()
            .values("advertiser")
            .annotate(total=Count("id"))
            .values("total")
        )
        queryset = (
            Advertiser.objects.filter(deleted_at__isnull=True)
            .select_related("plan", "portal")
            .annotate(properties_count=Coalesce(Subquery(totals, output_field=IntegerField()), 0))
        )
        if self.action == "list":
            return with_import_status(queryset)
        if self.action == "options_list":
            return queryset
        return queryset.select_related(
            "user", "integration", "integration__integrator"
        ).prefetch_related("advertiser_cities")

    def create(self, request, *args, **kwargs):
        """
        Cria o anunciante com integração e cidades; `slug` ausente é gerado de `name`

        Returns:
            envelope com os dados do anunciante criado
        """
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.instance = self._service().create(serializer.validated_data)

    def update(self, request, *args, **kwargs):
        """
        Atualiza o anunciante; `integration` faz upsert e `cities` substitui a lista

        Returns:
            envelope com os dados do anunciante atualizado
        """
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        serializer.instance = self._service().update(
            serializer.instance, serializer.validated_data
        )

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        """
        Totais de anunciantes para o painel inicial

        Returns:
            envelope com os contadores (ver docs/index.md)
        """
        return envelope_success(data=AdvertiserService.summary())

    def _service(self) -> AdvertiserService:
        return AdvertiserService(user=self.request.user)
