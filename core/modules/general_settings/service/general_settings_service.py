from __future__ import annotations

from core.models import GeneralSettings


def update_general_settings(data: dict, user=None) -> GeneralSettings:
    """
    Grava os campos recebidos na linha única das configurações gerais

    Args:
        data: campos validados pelo ``GeneralSettingsSerializer``
        user: quem alterou (``updated_by``)

    Returns:
        as configurações atualizadas
    """
    config = GeneralSettings.load()
    for field, value in data.items():
        setattr(config, field, value)
    if user is not None and getattr(user, "is_authenticated", False):
        config.updated_by = user
    config.save()
    return config
