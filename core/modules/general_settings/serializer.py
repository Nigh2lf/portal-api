from rest_framework import serializers

from core.models import GeneralSettings


class GeneralSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = GeneralSettings
        fields = ["id", "xml_import_notify_enabled", "xml_import_notify_email", "updated_at"]
        read_only_fields = ["id", "updated_at"]

    def validate_xml_import_notify_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        enabled = attrs.get(
            "xml_import_notify_enabled", getattr(self.instance, "xml_import_notify_enabled", False)
        )
        email = attrs.get(
            "xml_import_notify_email", getattr(self.instance, "xml_import_notify_email", "")
        )
        if enabled and not email:
            raise serializers.ValidationError(
                {
                    "xml_import_notify_email": [
                        "Informe o e-mail para ligar os avisos da importação."
                    ]
                }
            )
        return attrs
