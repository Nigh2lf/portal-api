from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers


def image_url(file, request=None):
    """Retorna a URL pública (absoluta quando há request) do arquivo ou `None` se vazio."""
    try:
        if not file:
            return None
        url = file.url
    except Exception:  # noqa: BLE001 - storage pode falhar; nunca quebrar serializer
        return None
    if request is not None and url.startswith("/"):
        return request.build_absolute_uri(url)
    return url


@extend_schema_field(serializers.URLField(allow_null=True))
class ImageUrlField(serializers.ReadOnlyField):
    def to_representation(self, value):
        request = self.context.get("request") if self.context else None
        return image_url(value, request)


class PhoneField(serializers.CharField):
    """
    Telefone gravado só com dígitos (DDD + número, sem o 55): "(24) 99999-9116" → "24999999116"

    Com ``require_area_code`` (padrão), exige 10 ou 11 dígitos. Nos formulários de visitante
    use ``require_area_code=False``: o número é limpo, mas nunca barra o lead.
    """

    default_error_messages = {"invalid_phone": "Informe o telefone com DDD (10 ou 11 dígitos)."}

    def __init__(self, *, require_area_code=True, **kwargs):
        self.require_area_code = require_area_code
        kwargs.setdefault("max_length", 30)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        from core.services.phones import is_valid_phone, normalize_phone

        digits = normalize_phone(super().to_internal_value(data))
        if digits and self.require_area_code and not is_valid_phone(digits):
            self.fail("invalid_phone")
        return digits
