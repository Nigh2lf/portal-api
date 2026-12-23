from datetime import datetime, timedelta

from rest_framework import serializers

from advertiser.modules.stats.service.stats_service import STATS_TZ, _next_month
from core.models import Advertiser, Portal

MAX_DAYS = 366
MAX_SEND = 1000


def _validate_period(attrs):
    """Sem datas, o mês corrente (como o legado); no máximo ``MAX_DAYS`` dias."""
    today = datetime.now(STATS_TZ).date()
    start = attrs.get("start") or today.replace(day=1)
    end = attrs.get("end") or (_next_month(start) - timedelta(days=1))
    if start > end:
        raise serializers.ValidationError({"start": ["A data inicial deve ser anterior à final."]})
    if (end - start).days + 1 > MAX_DAYS:
        raise serializers.ValidationError({"start": [f"O período pode ter no máximo {MAX_DAYS} dias."]})
    attrs["start"] = start
    attrs["end"] = end
    return attrs


class AdvertiserStatsQuerySerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    portal = serializers.PrimaryKeyRelatedField(queryset=Portal.objects.all(), required=False)

    def validate(self, attrs):
        return _validate_period(attrs)


class AdvertiserReportPreviewQuerySerializer(serializers.Serializer):
    advertiser = serializers.PrimaryKeyRelatedField(queryset=Advertiser.objects.alive().select_related("portal"))
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)

    def validate(self, attrs):
        return _validate_period(attrs)


class AdvertiserReportSendSerializer(serializers.Serializer):
    advertisers = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, max_length=MAX_SEND
    )
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)

    def validate(self, attrs):
        return _validate_period(attrs)
