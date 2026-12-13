from rest_framework import serializers

from core.models import Dispatch
from core.modules.dispatch.service import can_resend


class DispatchListSerializer(serializers.ModelSerializer):
    portal_name = serializers.CharField(source="portal.name", read_only=True, allow_null=True)
    advertiser_name = serializers.CharField(source="advertiser.name", read_only=True, allow_null=True)
    can_resend = serializers.SerializerMethodField()

    class Meta:
        model = Dispatch
        fields = (
            "id",
            "channel",
            "kind",
            "status",
            "recipient",
            "recipient_name",
            "subject",
            "portal",
            "portal_name",
            "advertiser",
            "advertiser_name",
            "source_type",
            "source_id",
            "attempts",
            "sent_at",
            "delivery_event",
            "delivery_event_at",
            "can_resend",
            "created_at",
        )

    def get_can_resend(self, obj) -> bool:
        return can_resend(obj)


class DispatchDetailSerializer(DispatchListSerializer):
    updated_by_email = serializers.CharField(source="updated_by.email", read_only=True, allow_null=True)

    class Meta(DispatchListSerializer.Meta):
        fields = (
            *DispatchListSerializer.Meta.fields,
            "cc",
            "reply_to",
            "request_payload",
            "response",
            "provider_message_id",
            "delivery_detail",
            "updated_by_email",
            "updated_at",
        )
