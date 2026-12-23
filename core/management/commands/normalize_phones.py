"""Deixa só dígitos nos telefones já gravados (DDD + número, sem o 55), como a API passou a gravar.

Sem ``--apply`` só mostra o que mudaria. Usa ``update`` direto: não dispara sinais nem
mexe em ``updated_at``.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import (
    Advertiser,
    AdvertiserLead,
    ContactMessage,
    Portal,
    PropertyInquiry,
    PropertyRequest,
)
from core.services.phones import normalize_phone

TARGETS = (
    (Portal, ("phone", "whatsapp")),
    (Advertiser, ("phone", "phone_secondary", "whatsapp")),
    (PropertyInquiry, ("phone",)),
    (ContactMessage, ("phone",)),
    (PropertyRequest, ("phone",)),
    (AdvertiserLead, ("phone",)),
)


class Command(BaseCommand):
    help = "Grava os telefones só com dígitos (sem máscara e sem o 55). Sem --apply, só simula."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Grava as mudanças (padrão: só mostra).")

    def handle(self, *args, **options):
        apply = options["apply"]
        total = 0
        with transaction.atomic():
            for model, fields in TARGETS:
                manager = model._base_manager  # inclui excluídos logicamente
                for field in fields:
                    changed = 0
                    for pk, value in manager.exclude(**{field: ""}).values_list("pk", field).iterator():
                        clean = normalize_phone(value)
                        if clean == value:
                            continue
                        changed += 1
                        if changed <= 3:
                            self.stdout.write(f"  {model.__name__}.{field}: {value!r} -> {clean!r}")
                        if apply:
                            manager.filter(pk=pk).update(**{field: clean})
                    if changed:
                        self.stdout.write(f"{model.__name__}.{field}: {changed} a mudar")
                    total += changed
            if not apply:
                transaction.set_rollback(True)
        verb = "gravados" if apply else "a gravar (simulação; use --apply)"
        self.stdout.write(self.style.SUCCESS(f"{total} telefone(s) {verb}."))
