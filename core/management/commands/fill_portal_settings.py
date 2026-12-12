"""fill_portal_settings — completa a configuração dos portais com os dados públicos do legado.

Fonte: ``Global.php`` de cada cidade (telefone, endereço, SEO, redes sociais, GA4 e a
chave pública do reCAPTCHA v3) e ``PORTAL_DEFAULTS`` do ``import_legacy``. Nenhum segredo
entra aqui: a chave secreta do reCAPTCHA vai em ``RECAPTCHA_SECRET_KEY`` no ``.env``.

Só preenche campo vazio ou genérico (igual ao nome do portal ou "Imóveis em <cidade>").
Sem ``--apply`` só mostra o que mudaria. Os textos de Juiz de Fora e Nova Friburgo no
legado foram copiados de outras cidades, então deles só vêm GA4 e reCAPTCHA.

    python manage.py fill_portal_settings
    python manage.py fill_portal_settings --apply
    python manage.py fill_portal_settings --portal petropolis --apply
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from core.management.commands.import_legacy import PORTAL_DEFAULTS
from core.models import Portal

# Chave pública (site key) do reCAPTCHA v3 do legado, a mesma nos cinco Global.php.
# Ela só funciona nos domínios cadastrados no Google: até a virada do DNS, inclua os
# domínios de homologação no console do reCAPTCHA ou deixe RECAPTCHA_SECRET_KEY vazia.
LEGACY_RECAPTCHA_SITE_KEY = "6LeRN4sqAAAAAAopmqNtdmwJVBfORJIQ0j1_EetD"
LEGACY_PHONE = "(24) 2222-4299"
LEGACY_WHATSAPP = "5524922224299"
LEGACY_ADDRESS = "Estr. União e Indústria, 9300/12 - Itaipava, Petrópolis - RJ, 25730-735"

# Global.php de cada portal (legacy_id do Portal).
LEGACY_GLOBALS = {
    1: {
        "phone": LEGACY_PHONE,
        "whatsapp": LEGACY_WHATSAPP,
        "address": LEGACY_ADDRESS,
        "seo_keywords": (
            "Casa Petrópolis, Casa Itaipava, Itaipava venda, imoveis na serra, Apartamento Petrópolis, "
            "Serra Petrópolis, Imobiliarias Serra, Itaipava rj, casas para alugar em petropolis, "
            "imobiliarias em petropolis, casas a venda em petropolis, classificados de imóveis"
        ),
        "ga4_measurement_id": "G-CE60MVTX4W",
    },
    2: {"instagram_url": "https://www.instagram.com/teresopolisimoveis/", "ga4_measurement_id": "G-QS1V8ETPDD"},
    3: {"ga4_measurement_id": "G-64T2HR94QW"},
    4: {"ga4_measurement_id": "G-HFNL339TT9"},
    5: {"ga4_measurement_id": "G-1HLG8MYLRM"},
}

FIELDS = (
    "phone",
    "whatsapp",
    "address",
    "seo_title",
    "seo_description",
    "seo_keywords",
    "about_text",
    "facebook_url",
    "instagram_url",
    "ga4_measurement_id",
    "recaptcha_site_key",
)


def legacy_values(legacy_id: int) -> dict:
    defaults = {k: v for k, v in PORTAL_DEFAULTS.get(legacy_id, {}).items() if k in FIELDS}
    return {**defaults, **LEGACY_GLOBALS.get(legacy_id, {}), "recaptcha_site_key": LEGACY_RECAPTCHA_SITE_KEY}


def is_placeholder(portal: Portal, value: str) -> bool:
    value = (value or "").strip()
    if not value:
        return True
    city = portal.main_city.name if portal.main_city_id else ""
    return value in {portal.name, f"Imóveis em {city}"}


class Command(BaseCommand):
    help = "Preenche telefone, SEO, redes sociais, GA4 e reCAPTCHA dos portais com os dados públicos do legado."

    def add_arguments(self, parser):
        parser.add_argument("--portal", action="append", default=[], help="Slug do portal (pode repetir). Padrão: todos.")
        parser.add_argument("--apply", action="store_true", help="Grava. Sem ele, só mostra o que mudaria.")

    def handle(self, *args, **options):
        portals = Portal.objects.exclude(legacy_id=None).select_related("main_city").order_by("legacy_id")
        if options["portal"]:
            portals = portals.filter(slug__in=options["portal"])
        total = 0
        for portal in portals:
            changes = {
                field: value
                for field, value in legacy_values(portal.legacy_id).items()
                if value and is_placeholder(portal, getattr(portal, field)) and getattr(portal, field) != value
            }
            if not changes:
                self.stdout.write(f"{portal.name}: nada a preencher")
                continue
            self.stdout.write(self.style.MIGRATE_HEADING(f"{portal.name}:"))
            for field, value in changes.items():
                before = getattr(portal, field) or "(vazio)"
                self.stdout.write(f"  {field}: {before[:60]!s} -> {value[:80]}")
                setattr(portal, field, value)
            total += len(changes)
            if options["apply"]:
                # save() dispara a invalidação do cache público do portal.
                portal.save(update_fields=[*changes, "updated_at"])
        verb = "gravado(s)" if options["apply"] else "a gravar (rode com --apply)"
        self.stdout.write(self.style.SUCCESS(f"{total} campo(s) {verb}."))
