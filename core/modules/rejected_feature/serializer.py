from rest_framework import serializers

from core.models import Feature, RejectedFeature


class RejectedFeatureSerializer(serializers.ModelSerializer):
    class Meta:
        model = RejectedFeature
        fields = ("id", "scope", "name", "properties_count", "last_seen_at", "created_at")
        read_only_fields = fields


class RejectedFeatureLinkSerializer(serializers.Serializer):
    feature = serializers.PrimaryKeyRelatedField(queryset=Feature.objects.all())
