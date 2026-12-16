"""seed_admin_profile — cria o perfil ``ADMINISTRADOR`` e vincula todas as
``Permission`` já cadastradas (backfill).

Daqui pra frente o signal ``core/signals_admin_profile.py`` vincula sozinho
toda ``Permission`` nova; este comando só cobre o que já existia antes dele.

Idempotente: usa get_or_create.
"""

from django.core.management.base import BaseCommand

from core.models import Permission, ProfilePermission
from core.services.admin_access import get_admin_profile


class Command(BaseCommand):
    help = "Cria o perfil ADMINISTRADOR e vincula todas as Permission existentes."

    def handle(self, *args, **options):
        profile = get_admin_profile()
        linked = 0

        for permission in Permission.objects.all():
            _, created = ProfilePermission.objects.get_or_create(profile=profile, permission=permission)
            linked += created

        self.stdout.write(
            self.style.SUCCESS(
                f"Perfil {profile.name}: +{linked} vínculos novos "
                f"({ProfilePermission.objects.filter(profile=profile).count()} no total)."
            )
        )
