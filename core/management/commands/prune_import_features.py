"""Devolve o catálogo de características ao que foi cadastrado de propósito.

Até a D19 a importação XML (e o ``import_legacy``) criava uma ``Feature`` para cada nome
desconhecido. Este comando remove essas: ficam as que vieram do catálogo do legado
(``legacy_id``) e as criadas por alguém no admin (``created_by``). Nos imóveis, o vínculo com
uma removida vira texto livre (``extra_features`` / ``extra_condominium_features``), ou vínculo
com a característica mantida que responde pelo mesmo nome (nome ou sinônimo).

    python manage.py prune_import_features --dry-run
    python manage.py prune_import_features
"""

from __future__ import annotations

import csv
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from core.models import Feature, Property
from core.services.public_cache import invalidation_batch
from xml_import.formats.base import normalize_name
from xml_import.services.features import (
    EXTRA_FIELDS,
    MAX_EXTRA_NAMES,
    FeatureCatalog,
    sync_rejected_features,
)

CHUNK = 500


class Command(BaseCommand):
    help = "Remove do catálogo as características criadas pela importação; nos imóveis elas viram texto livre."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Só mostra os totais, não grava.")
        parser.add_argument(
            "--backup",
            default="",
            help="Arquivo CSV com as características removidas (padrão: features-removidas-<data>.csv na pasta atual).",
        )

    def handle(self, *args, **options):
        removable = Feature.objects.filter(legacy_id__isnull=True, created_by__isnull=True)
        kept = Feature.objects.exclude(pk__in=removable.values("pk"))
        catalog = FeatureCatalog(kept.filter(is_active=True).order_by("sort_order", "created_at"))
        removed = {f.pk: f for f in removable}
        through = Property.features.through
        links = list(
            through.objects.filter(feature_id__in=removed).values_list("property_id", "feature_id")
        )
        by_property = defaultdict(list)
        for property_id, feature_id in links:
            by_property[property_id].append(removed[feature_id])

        relinked = sum(
            1 for fs in by_property.values() for f in fs if catalog.match(f.scope, f.name)
        )
        self.stdout.write(f"Características mantidas: {kept.count()}")
        self.stdout.write(f"Características a remover: {len(removed)}")
        self.stdout.write(
            f"Vínculos afetados: {len(links)} em {len(by_property)} imóveis "
            f"({relinked} passam para uma característica mantida, {len(links) - relinked} viram texto)"
        )
        if options["dry_run"]:
            self.stdout.write("Simulação: nada foi gravado.")
            return
        if not removed:
            return

        backup = options["backup"] or f"features-removidas-{timezone.now():%Y%m%d-%H%M%S}.csv"
        with open(backup, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["id", "scope", "name", "properties"])
            for f in removable.annotate(total=Count("properties")).order_by("scope", "name"):
                writer.writerow([f.pk, f.scope, f.name, f.total])
        self.stdout.write(f"Cópia das removidas: {backup}")

        with invalidation_batch(user="prune_import_features", everything=True, wait_site=True):
            ids = list(by_property)
            for start in range(0, len(ids), CHUNK):
                self._convert(ids[start : start + CHUNK], by_property, catalog, through)
            # O que sobrou são características sem imóvel; os vínculos já foram tratados acima.
            Feature.objects.filter(pk__in=removed).delete()
        self.stdout.write(f"Nomes na lista de rejeitadas: {sync_rejected_features()}")
        self.stdout.write(self.style.SUCCESS("Catálogo limpo."))

    @staticmethod
    def _convert(property_ids, by_property, catalog, through):
        fields = list(EXTRA_FIELDS.values())
        changed, new_links = [], []
        for prop in Property.objects.filter(pk__in=property_ids).only("pk", *fields):
            lists = {scope: list(getattr(prop, field) or []) for scope, field in EXTRA_FIELDS.items()}
            seen = {scope: {normalize_name(n) for n in names} for scope, names in lists.items()}
            for feature in by_property[prop.pk]:
                target = catalog.match(feature.scope, feature.name)
                if target is not None:
                    new_links.append(through(property_id=prop.pk, feature_id=target.pk))
                    continue
                key = normalize_name(feature.name)
                if key not in seen[feature.scope] and len(lists[feature.scope]) < MAX_EXTRA_NAMES:
                    seen[feature.scope].add(key)
                    lists[feature.scope].append(feature.name)
            for scope, field in EXTRA_FIELDS.items():
                setattr(prop, field, lists[scope])
            changed.append(prop)
        with transaction.atomic():
            Property.objects.bulk_update(changed, fields, batch_size=CHUNK)
            through.objects.bulk_create(new_links, batch_size=1000, ignore_conflicts=True)
            through.objects.filter(
                property_id__in=property_ids,
                feature_id__in={f.pk for p in property_ids for f in by_property[p]},
            ).delete()
