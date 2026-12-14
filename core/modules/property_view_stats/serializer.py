from datetime import datetime, timedelta

from rest_framework import serializers

from core.models import PropertyView
from core.modules.property_view_stats.service.property_view_stats_service import STATS_TZ

DEFAULT_DAYS = 30
MAX_DAYS = 366


class PropertyViewStatsQuerySerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    advertiser = serializers.UUIDField(required=False)
    portal = serializers.UUIDField(required=False)

    def validate(self, attrs):
        today = datetime.now(STATS_TZ).date()
        end = attrs.get("end") or today
        start = attrs.get("start") or end - timedelta(days=DEFAULT_DAYS - 1)
        if start > end:
            raise serializers.ValidationError(
                {"start": ["A data inicial deve ser anterior à final."]}
            )
        if (end - start).days + 1 > MAX_DAYS:
            raise serializers.ValidationError(
                {"start": [f"O período pode ter no máximo {MAX_DAYS} dias."]}
            )
        attrs["start"] = start
        attrs["end"] = end
        return attrs


class PropertyViewDayQuerySerializer(serializers.Serializer):
    date = serializers.DateField()
    advertiser = serializers.UUIDField(required=False)
    portal = serializers.UUIDField(required=False)


class PropertyViewListSerializer(serializers.ModelSerializer):
    property_title = serializers.CharField(source="property.title", read_only=True, default=None)
    advertiser_name = serializers.CharField(source="advertiser.name", read_only=True)
    portal_name = serializers.CharField(source="portal.name", read_only=True)

    class Meta:
        model = PropertyView
        fields = (
            "id",
            "created_at",
            "property",
            "property_reference_code",
            "property_title",
            "advertiser",
            "advertiser_name",
            "portal",
            "portal_name",
            "ip_address",
            "is_mobile",
            "referer",
        )
