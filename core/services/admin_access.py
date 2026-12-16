"""Acesso completo do papel Administrador ao painel.

Administradores são ``User`` com ``role=ADMIN`` e o perfil RBAC
``ADMINISTRADOR``, que reúne **todas** as ``Permission`` cadastradas. O
vínculo com permissões novas é automático (``core/signals_admin_profile.py``
liga toda ``Permission`` criada a este perfil); aqui só vinculamos o usuário.
"""

from core.models import Profile, UserProfile

ADMIN_PROFILE_NAME = "ADMINISTRADOR"


def get_admin_profile():
    profile, _ = Profile.objects.get_or_create(name=ADMIN_PROFILE_NAME, defaults={"is_active": True})
    return profile


def grant_full_access(user):
    """
    Vincula o usuário ao perfil ADMINISTRADOR (idempotente)

    Args:
        user: User com role=ADMIN

    Returns:
        UserProfile criado ou existente
    """
    link, _ = UserProfile.objects.get_or_create(user=user, profile=get_admin_profile())
    return link
