from datetime import datetime, timedelta

from rest_framework import serializers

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
