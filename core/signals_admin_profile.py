"""Mantém o perfil ADMINISTRADOR com todas as permissões, sem sincronização manual.

Toda vez que uma ``Permission`` é criada (seed inicial, ``seedpermissions`` ou a
skill que cria um módulo novo), este signal vincula essa permissão ao perfil
ADMINISTRADOR (``core/services/admin_access.py``). Assim "Administrador é
completo" continua valendo mesmo depois que um módulo novo entrar no sistema,
sem precisar rodar nenhum comando de novo.
"""

from __future__ import annotations

from django.db.models.signals import post_save

from core.models import Permission, ProfilePermission


def _link_to_admin_profile(sender, instance, created, **kwargs):
    if not created:
        return
    from core.services.admin_access import get_admin_profile

    ProfilePermission.objects.get_or_create(profile=get_admin_profile(), permission=instance)


def connect():
    post_save.connect(_link_to_admin_profile, sender=Permission, dispatch_uid="admin_profile_link_permission")
