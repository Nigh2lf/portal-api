from rest_framework import serializers

from core.models import ContactMessage


class ContactMessageListSerializer(serializers.ModelSerializer):
    portal_name = serializers.CharField(source="portal.name", read_only=True)

    class Meta:
        model = ContactMessage
        fields = (
            "id",
            "name",
            "email",
            "phone",
            "subject",
            "portal",
            "portal_name",
            "created_at",
        )


class ContactMessageDetailSerializer(serializers.ModelSerializer):
    portal_name = serializers.CharField(source="portal.name", read_only=True)
    deleted_by_email = serializers.CharField(source="deleted_by.email", read_only=True, allow_null=True)

    class Meta:
        model = ContactMessage
        fields = (
            "id",
            "name",
            "email",
            "phone",
            "subject",
            "message",
            "portal",
            "portal_name",
            "ip_address",
            "referer",
            "is_mobile",
            "recaptcha_status",
            "recaptcha_score",
            "deleted_at",
            "deleted_by_email",
            "legacy_id",
            "created_at",
            "updated_at",
        )
