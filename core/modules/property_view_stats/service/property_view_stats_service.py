from datetime import datetime, time, timedelta, timezone

from django.db.models import Count, Q
from django.db.models.functions import TruncDate

from core.models import Advertiser, Property, PropertyView

# Brasília sem horário de verão desde 2019. Offset fixo em vez de "America/Sao_Paulo"
# porque o CONVERT_TZ do MySQL com nome de fuso depende das tabelas de fuso carregadas.
STATS_TZ = timezone(timedelta(hours=-3))
TOP_LIMIT = 10


class PropertyViewStatsService:
    def __init__(self, start, end, advertiser=None, portal=None):
        self.start = start
        self.end = end
        self.advertiser = advertiser
        self.portal = portal

    def report(self):
        """
        Visualizações do detalhe dos imóveis no site, por dia, no período e recorte pedidos

        Returns:
            dict com ``start``, ``end``, ``total``, ``mobile_views``, ``properties_viewed``,
            ``daily_average``, ``days[]``, ``top_properties[]`` e ``top_advertisers[]``
        """
        days = self._daily()
        total = sum(day["views"] for day in days)
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "total": total,
            "mobile_views": sum(day["mobile_views"] for day in days),
            "properties_viewed": self.views()
            .exclude(property__isnull=True)
            .values("property_id")
            .distinct()
            .count(),
            "daily_average": round(total / len(days), 1) if days else 0,
            "days": days,
            "top_properties": self._top_properties(),
            "top_advertisers": [] if self.advertiser else self._top_advertisers(),
        }

    def views(self):
        """
        Visualizações do período e do recorte, sem ordenação

        Returns:
            QuerySet de ``PropertyView``
        """
        lower = datetime.combine(self.start, time.min, tzinfo=STATS_TZ)
        upper = datetime.combine(self.end + timedelta(days=1), time.min, tzinfo=STATS_TZ)
        queryset = PropertyView.objects.filter(created_at__gte=lower, created_at__lt=upper)
        if self.advertiser:
            queryset = queryset.filter(advertiser_id=self.advertiser)
        if self.portal:
            queryset = queryset.filter(portal_id=self.portal)
        return queryset.order_by()

    def _daily(self):
        rows = (
            self.views()
            .annotate(day=TruncDate("created_at", tzinfo=STATS_TZ))
            .values("day")
            .annotate(views=Count("id"), mobile_views=Count("id", filter=Q(is_mobile=True)))
        )
        by_day = {row["day"]: row for row in rows}
        days = []
        cursor = self.start
        while cursor <= self.end:
            row = by_day.get(cursor, {})
            days.append(
                {
                    "date": cursor.isoformat(),
                    "views": row.get("views", 0),
                    "mobile_views": row.get("mobile_views", 0),
                }
            )
            cursor += timedelta(days=1)
        return days

    def _top_properties(self):
        # Agrupa só por ``property_id``: incluir ``property_reference_code`` no GROUP BY obriga o
        # MySQL a ler as linhas (o código não cabe no índice) e dobra o tempo da consulta. Os
        # imóveis apagados (FK SET_NULL) caem todos numa linha sem código, que o site mostra como
        # "Imóvel excluído".
        rows = list(
            self.views()
            .values("property_id")
            .annotate(views=Count("id"))
            .order_by("-views")[:TOP_LIMIT]
        )
        ids = [row["property_id"] for row in rows if row["property_id"]]
        details = {
            prop["id"]: prop
            for prop in Property.objects.filter(pk__in=ids).values(
                "id", "reference_code", "title", "advertiser__name"
            )
        }
        result = []
        for row in rows:
            detail = details.get(row["property_id"], {})
            result.append(
                {
                    "property": row["property_id"],
                    "reference_code": detail.get("reference_code", ""),
                    "title": detail.get("title", ""),
                    "advertiser_name": detail.get("advertiser__name", ""),
                    "views": row["views"],
                }
            )
        return result

    def _top_advertisers(self):
        rows = list(
            self.views()
            .values("advertiser_id")
            .annotate(views=Count("id"))
            .order_by("-views")[:TOP_LIMIT]
        )
        names = dict(
            Advertiser.objects.filter(pk__in=[row["advertiser_id"] for row in rows]).values_list(
                "id", "name"
            )
        )
        return [
            {
                "advertiser": row["advertiser_id"],
                "name": names.get(row["advertiser_id"], ""),
                "views": row["views"],
            }
            for row in rows
        ]
