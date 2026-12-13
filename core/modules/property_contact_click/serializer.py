from rest_framework import serializers

from core.models import PropertyContactClick


class PropertyContactClickListSerializer(serializers.ModelSerializer):
    advertiser_name = serializers.CharField(source="advertiser.name", read_only=True)
    portal_name = serializers.CharField(source="portal.name", read_only=True)

    class Meta:
        model = PropertyContactClick
        fields = (
            "id",
            "channel",
            "property",
            "property_reference_code",
            "advertiser",
            "advertiser_name",
            "portal",
            "portal_name",
            "ip_address",
            "is_mobile",
            "created_at",
        )
