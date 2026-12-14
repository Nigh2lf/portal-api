from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.modules.property_view_stats.serializer import PropertyViewStatsQuerySerializer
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
