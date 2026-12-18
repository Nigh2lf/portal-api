from django.db import transaction
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.models import GeneralSettings
from core.modules.general_settings.serializer import GeneralSettingsSerializer
from core.modules.general_settings.service import update_general_settings


class GeneralSettingsViewSet(BaseViewSet):
    view_name = "general_settings"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]

    def list(self, request, *args, **kwargs):
        """
        Configurações gerais do sistema (linha única)

        Returns:
            envelope com `{id, xml_import_notify_enabled, xml_import_notify_email, updated_at}`
        """
        return envelope_success(data=GeneralSettingsSerializer(GeneralSettings.load()).data)

    @action(detail=False, methods=["patch"], url_path="update")
    @transaction.atomic
    def save_settings(self, request, *args, **kwargs):
        """
        Atualiza as configurações gerais (só os campos enviados)

        Returns:
            envelope com as configurações gravadas
        """
        serializer = GeneralSettingsSerializer(
            GeneralSettings.load(), data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        config = update_general_settings(serializer.validated_data, user=request.user)
        return envelope_success(
            data=GeneralSettingsSerializer(config).data, message="Configurações salvas."
        )
