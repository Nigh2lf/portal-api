"""Login com a senha do portal legado.

Os anunciantes migrados pelo ``import_legacy`` receberam usuário com senha
aleatória; a senha que eles conhecem ficou em ``Advertiser.legacy_password_md5``
(``md5()`` puro do PHP, hex minúsculo). O front já manda a senha como
``MD5(senha)`` em hex maiúsculo, então basta comparar sem diferenciar maiúsculas.

Na primeira vez que bate, a senha vira o hash normal do Django e o md5 é apagado
(``User.save`` apaga o md5 em qualquer troca de senha), então esse caminho só
funciona uma vez por anunciante.
"""

from __future__ import annotations

import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class LegacyPasswordBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        email = kwargs.get(User.USERNAME_FIELD, username)
        if not email or not password:
            return None
        user = User.objects.filter(email__iexact=email.strip()).select_related("advertiser_profile").first()
        if user is None or not self.user_can_authenticate(user):
            return None
        advertiser = getattr(user, "advertiser_profile", None)
        legacy = (getattr(advertiser, "legacy_password_md5", "") or "").lower()
        if len(legacy) != 32 or not secrets.compare_digest(legacy, password.strip().lower()):
            return None
        user.set_password(password)
        user.save(update_fields=["password", "forgot_password_hash", "forgot_password_expire"])
        return user
