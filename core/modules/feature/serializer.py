from rest_framework import serializers

from core.models import Feature
from xml_import.services.features import alias_conflict, clean_aliases


class FeatureSerializer(serializers.ModelSerializer):
    import_aliases = serializers.ListField(
        child=serializers.CharField(max_length=100), required=False
    )

    class Meta:
        model = Feature
        fields = (
            "id",
            "scope",
            "name",
            "slug",
            "import_aliases",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {"slug": {"required": False, "allow_blank": True}}
        validators = []

    def validate(self, attrs):
        """Sinônimos limpos; nome ou sinônimo não pode ser de outra característica do mesmo escopo."""
        instance = self.instance
        scope = attrs.get("scope", getattr(instance, "scope", None))
        name = attrs.get("name", getattr(instance, "name", ""))
        if "import_aliases" in attrs:
            attrs["import_aliases"] = clean_aliases(name, attrs["import_aliases"])
        aliases = attrs.get("import_aliases", getattr(instance, "import_aliases", None) or [])
        conflict = alias_conflict(scope, [name, *aliases], exclude_pk=getattr(instance, "pk", None))
        if conflict:
            field = "name" if conflict[0] == name else "import_aliases"
            raise serializers.ValidationError(
                {field: [f'"{conflict[0]}" já é aceito como "{conflict[1].name}".']}
            )
        return attrs


class FeatureListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feature
        fields = (
            "id",
            "scope",
            "name",
            "slug",
            "import_aliases",
            "is_active",
            "sort_order",
            "created_at",
        )


class FeatureDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feature
        fields = (
            "id",
            "scope",
            "name",
            "slug",
            "import_aliases",
            "is_active",
            "sort_order",
            "legacy_id",
            "created_at",
            "updated_at",
        )
