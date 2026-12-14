from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.modules.property_view_stats.serializer import (
    PropertyViewDayQuerySerializer,
    PropertyViewListSerializer,
    PropertyViewStatsQuerySerializer,
)
from core.modules.property_view_stats.service import PropertyViewStatsService


class PropertyViewStatsViewSet(BaseViewSet):
    view_name = "property_view_stats"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]

    def list(self, request):
        """
        Visualizações dos imóveis no site por dia (`start`, `end`, `advertiser`, `portal`)

        Returns:
            envelope com o relatório do período (ver docs/index.md)
        """
        serializer = PropertyViewStatsQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return envelope_success(data=PropertyViewStatsService(**serializer.validated_data).report())

    @action(detail=False, methods=["get"], url_path="views")
    def views(self, request):
        """
        Cada visualização de um dia (`date`), mais recente primeiro, paginada

        Returns:
            envelope com a página de visualizações (ver docs/index.md)
        """
        query = PropertyViewDayQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        day = params.pop("date")
        # Pagina só a tabela de visualizações; imóvel, anunciante e portal vêm em consultas
        # à parte pelos ids da página, sem JOIN antes do LIMIT.
        queryset = (
            PropertyViewStatsService(start=day, end=day, **params)
            .views()
            .order_by("-created_at")
            .prefetch_related("property", "advertiser", "portal")
        )
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = PropertyViewListSerializer(page, many=True)
        return envelope_success(data=paginator.get_paginated_response(serializer.data).data)
