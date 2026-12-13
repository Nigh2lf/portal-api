from rest_framework import serializers

from core.models import RejectedSubmission


class RejectedSubmissionListSerializer(serializers.ModelSerializer):
    portal_name = serializers.CharField(source="portal.name", read_only=True, allow_null=True)

    class Meta:
        model = RejectedSubmission
        fields = (
            "id",
            "form",
            "reason",
            "name",
            "email",
            "phone",
            "portal",
            "portal_name",
            "ip_address",
            "recaptcha_score",
            "created_at",
        )


class RejectedSubmissionDetailSerializer(RejectedSubmissionListSerializer):
    class Meta(RejectedSubmissionListSerializer.Meta):
        fields = (
            *RejectedSubmissionListSerializer.Meta.fields,
            "message",
            "property_reference_code",
            "referer",
            "is_mobile",
            "recaptcha_action",
            "detail",
        )
