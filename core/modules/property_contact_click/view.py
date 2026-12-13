from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseModelViewSet
from core.classes.permission import CustomPermissionClass
from core.models import PropertyContactClick
from core.modules.property_contact_click.serializer import PropertyContactClickListSerializer


class PropertyContactClickViewSet(BaseModelViewSet):
    view_name = "property_contact_click"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]
    http_method_names = ["get", "head", "options"]
    serializer_class = PropertyContactClickListSerializer
    search_fields = ["property_reference_code", "ip_address"]
    filterset_fields = {
        "advertiser": ["exact"],
        "portal": ["exact"],
        "property": ["exact"],
        "channel": ["exact"],
        "is_mobile": ["exact"],
        "created_at": ["gte", "lte"],
    }
    ordering_fields = ["created_at", "channel"]
    ordering = ("-created_at",)

    def get_queryset(self):
        return PropertyContactClick.objects.select_related("advertiser", "portal")
