"""condense_statistics — totais mensais das estatísticas (legado: ``CondensarRelatorios.php``).

Para cada mês já fechado, grava por anunciante as visualizações, cliques em telefone e
WhatsApp e mensagens em ``PropertyViewMonthly``, e por anúncio as impressões e cliques em
``AdImpressionMonthly``. Rodar de novo recalcula os mesmos meses (idempotente).

Com ``--purge-views N``, depois de condensar apaga as visualizações de imóveis
(``PropertyView``) e as impressões de anúncios (``AdImpression``) dos meses anteriores aos
N últimos, como o legado fazia com ``EstatisticaImovelAcesso``. Cliques e mensagens ficam
inteiros. O painel do anunciante passa a ler esses meses do total mensal.

    python manage.py condense_statistics                    # os 2 últimos meses fechados
    python manage.py condense_statistics --months 12
    python manage.py condense_statistics --purge-views 13   # guarda 13 meses de visualizações
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Q
from django.utils import timezone

from core.models import (
    AdClick,
    AdImpression,
    AdImpressionMonthly,
    ContactChannel,
    PropertyContactClick,
    PropertyInquiry,
    PropertyView,
    PropertyViewMonthly,
)

TZ = ZoneInfo("America/Sao_Paulo")
DELETE_CHUNK = 5000


def month_start(dt):
    return dt.astimezone(TZ).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month(dt):
    return (dt.replace(day=28) + timedelta(days=4)).replace(day=1)


def previous_month(dt):
    return (dt - timedelta(days=1)).replace(day=1)


class Command(BaseCommand):
    help = "Condensa as estatísticas por mês (PropertyViewMonthly, AdImpressionMonthly) e, opcionalmente, apaga as visualizações antigas."

    def add_arguments(self, parser):
        parser.add_argument("--months", type=int, default=2, help="Meses fechados a (re)calcular, do último para trás. Padrão: 2.")
        parser.add_argument(
            "--purge-views",
            type=int,
            default=0,
            metavar="N",
            help="Depois de condensar, apaga PropertyView e AdImpression anteriores aos N últimos meses (N >= 3).",
        )
        parser.add_argument("--dry-run", action="store_true", help="Só mostra o que faria.")

    def handle(self, *args, **options):
        purge = options["purge_views"]
        if purge and purge < 3:
            raise CommandError("--purge-views precisa ser 3 ou mais (o painel mostra os últimos meses a partir do detalhe).")
        current = month_start(timezone.now())
        months = []
        start = previous_month(current)
        for _ in range(max(1, options["months"])):
            months.append(start)
            start = previous_month(start)

        cutoff = None
        if purge:
            cutoff = current
            for _ in range(purge - 1):
                cutoff = previous_month(cutoff)
            # Todo mês que vai ser apagado precisa estar condensado antes.
            oldest = PropertyView.objects.order_by("created_at").values_list("created_at", flat=True).first()
            if oldest is not None:
                cursor = month_start(oldest)
                while cursor < cutoff:
                    if cursor not in months:
                        months.append(cursor)
                    cursor = next_month(cursor)

        for start in sorted(months):
            self.condense_month(start, next_month(start), options["dry_run"])

        if cutoff is not None:
            self.purge_before(cutoff, options["dry_run"])

    def condense_month(self, start, end, dry_run):
        ym = start.strftime("%Y-%m")
        in_range = Q(created_at__gte=start, created_at__lt=end)
        totals: dict = {}

        def add(rows, field):
            for row in rows:
                totals.setdefault(row["advertiser_id"], {})[field] = row["total"]

        views = PropertyView.objects.filter(in_range).values("advertiser_id")
        add(views.annotate(total=Count("id")), "total_views")
        add(views.filter(is_mobile=True).annotate(total=Count("id")), "mobile_views")
        clicks = PropertyContactClick.objects.filter(in_range).values("advertiser_id")
        add(clicks.filter(channel=ContactChannel.PHONE).annotate(total=Count("id")), "phone_clicks")
        add(clicks.filter(channel=ContactChannel.WHATSAPP).annotate(total=Count("id")), "whatsapp_clicks")
        add(PropertyInquiry.objects.alive().filter(in_range).values("advertiser_id").annotate(total=Count("id")), "inquiries")

        ads: dict = {}
        for row in AdImpression.objects.filter(in_range).values("ad_id").annotate(total=Count("id")):
            ads.setdefault(row["ad_id"], {})["total_impressions"] = row["total"]
        for row in AdClick.objects.filter(in_range).values("ad_id").annotate(total=Count("id")):
            ads.setdefault(row["ad_id"], {})["total_clicks"] = row["total"]

        if not dry_run:
            for advertiser_id, values in totals.items():
                PropertyViewMonthly.objects.update_or_create(
                    advertiser_id=advertiser_id,
                    year_month=ym,
                    defaults={
                        "total_views": values.get("total_views", 0),
                        "mobile_views": values.get("mobile_views", 0),
                        "phone_clicks": values.get("phone_clicks", 0),
                        "whatsapp_clicks": values.get("whatsapp_clicks", 0),
                        "inquiries": values.get("inquiries", 0),
                    },
                )
            for ad_id, values in ads.items():
                AdImpressionMonthly.objects.update_or_create(
                    ad_id=ad_id,
                    year_month=ym,
                    defaults={
                        "total_impressions": values.get("total_impressions", 0),
                        "total_clicks": values.get("total_clicks", 0),
                    },
                )
        self.stdout.write(f"{ym}: {len(totals)} anunciante(s), {len(ads)} anúncio(s)")

    def purge_before(self, cutoff: datetime, dry_run):
        for model in (PropertyView, AdImpression):
            old = model.objects.filter(created_at__lt=cutoff)
            if dry_run:
                self.stdout.write(f"{model.__name__}: {old.count()} registro(s) antes de {cutoff:%Y-%m} seriam apagados")
                continue
            removed = 0
            while True:
                ids = list(old.values_list("pk", flat=True)[:DELETE_CHUNK])
                if not ids:
                    break
                removed += model.objects.filter(pk__in=ids).delete()[0]
            self.stdout.write(f"{model.__name__}: {removed} registro(s) antes de {cutoff:%Y-%m} apagados")
