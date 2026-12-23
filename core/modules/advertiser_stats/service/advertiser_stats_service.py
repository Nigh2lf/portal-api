"""Resumo de estatísticas por anunciante no admin e envio do relatório por e-mail.

Legado: ``Estatistica.php`` (tabela) e ``EstatisticaDispararRelatorio.php`` (envio).
Os números de cada linha são os mesmos do relatório que o anunciante recebe
(``AdvertiserStatsService.period``), só que calculados para todos de uma vez, em
consultas agrupadas por anunciante em vez de uma rodada de consultas por linha.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from django.db.models import Count, Q, Sum

from advertiser.modules.stats.service.stats_service import (
    STATS_TZ,
    AdvertiserStatsService,
    _next_month,
)
from core.models import (
    Advertiser,
    ContactChannel,
    Property,
    PropertyContactClick,
    PropertyInquiry,
    PropertyRequest,
    PropertyView,
    PropertyViewMonthly,
)
from core.services.portal_emails import send_monthly_report_email
from core.services.portal_urls import absolute_media_url

logger = logging.getLogger(__name__)

MONTHS = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)
# Anunciante importado sem e-mail real recebe este endereço provisório.
PLACEHOLDER_EMAIL_DOMAIN = "@sem-email.local"


def _is_full_month(start: date, end: date) -> bool:
    return start.day == 1 and start.year == end.year and start.month == end.month and _next_month(start) - timedelta(days=1) == end


def period_label(start: date, end: date) -> str:
    """"Novembro/2026" para um mês fechado; senão "01/12/2026 a 22/12/2026"."""
    if _is_full_month(start, end):
        return f"{MONTHS[start.month - 1]}/{start.year}"
    return f"{start:%d/%m/%Y} a {end:%d/%m/%Y}"


def period_heading(start: date, end: date) -> str:
    """Título do e-mail: "Relatório mensal" só para mês fechado."""
    return "Relatório mensal" if _is_full_month(start, end) else "Relatório do período"


def has_real_email(advertiser) -> bool:
    return bool(advertiser.email) and not advertiser.email.endswith(PLACEHOLDER_EMAIL_DOMAIN)


class AdvertiserStatsSummaryService:
    def __init__(self, start: date, end: date, portal=None):
        self.start = start
        self.end = end
        self.portal = portal

    # ------------------------------------------------------------------ resumo
    def summary(self) -> dict:
        """
        Uma linha por anunciante publicado, mais os totais

        Proprietários (pessoa física) não têm linha própria: entram somados em ``owners``,
        como no legado.

        Returns:
            dict com ``start``, ``end``, ``period_label``, ``rows[]``, ``owners`` e ``totals``
            (campos em docs/index.md)
        """
        advertisers = list(self.advertisers())
        ids = [a.pk for a in advertisers]
        lower = datetime.combine(self.start, time.min, tzinfo=STATS_TZ)
        upper = datetime.combine(self.end + timedelta(days=1), time.min, tzinfo=STATS_TZ)
        in_range = Q(created_at__gte=lower, created_at__lt=upper)

        properties = self._count_by_advertiser(
            Property.objects.filter(advertiser_id__in=ids, deleted_at__isnull=True, is_active=True)
        )
        views = self._count_by_advertiser(PropertyView.objects.filter(in_range, advertiser_id__in=ids))
        for advertiser_id, total in self._purged_views(ids).items():
            views[advertiser_id] = views.get(advertiser_id, 0) + total
        inquiries = self._count_by_advertiser(PropertyInquiry.objects.alive().filter(in_range, advertiser_id__in=ids))
        phone, whatsapp = {}, {}
        clicks = (
            PropertyContactClick.objects.filter(in_range, advertiser_id__in=ids)
            .values("advertiser_id", "channel")
            .annotate(total=Count("id"))
        )
        for row in clicks:
            if row["channel"] == ContactChannel.PHONE:
                phone[row["advertiser_id"]] = row["total"]
            elif row["channel"] == ContactChannel.WHATSAPP:
                whatsapp[row["advertiser_id"]] = row["total"]
        # Encomendas: a versão "parceiro" vai a todo anunciante do portal que recebe encomendas.
        requests_by_portal = dict(
            PropertyRequest.objects.alive()
            .filter(in_range, is_partner_broadcast=True)
            .values("portal_id")
            .annotate(total=Count("id"))
            .values_list("portal_id", "total")
        )

        rows = []
        owners = {"count": 0, "properties": 0, "views": 0, "phone_clicks": 0, "whatsapp_clicks": 0, "inquiries": 0, "total_leads": 0}
        for advertiser in advertisers:
            pk = advertiser.pk
            row = {
                "id": str(pk),
                "name": advertiser.name,
                "type": advertiser.type,
                "type_label": advertiser.get_type_display(),
                "portal": str(advertiser.portal_id),
                "portal_name": advertiser.portal.name,
                "logo_url": absolute_media_url(advertiser.logo) or None,
                "email": advertiser.email if has_real_email(advertiser) else "",
                "notify_by_email": advertiser.notify_by_email,
                "properties": properties.get(pk, 0),
                "views": views.get(pk, 0),
                "phone_clicks": phone.get(pk, 0),
                "whatsapp_clicks": whatsapp.get(pk, 0),
                "inquiries": inquiries.get(pk, 0),
                "property_requests": requests_by_portal.get(advertiser.portal_id, 0)
                if advertiser.receives_property_requests
                else 0,
            }
            row["total_leads"] = row["phone_clicks"] + row["whatsapp_clicks"] + row["inquiries"] + row["property_requests"]
            row["performance"] = round(row["total_leads"] / row["properties"] * 100, 2) if row["properties"] else None
            # Legado: marcado quando teve contato no período e ainda tem imóvel no ar. Como no
            # legado, "notificar por e-mail" não entra: o envio pelo admin é escolha de quem envia.
            row["suggested"] = bool(
                row["email"]
                and row["properties"]
                and row["phone_clicks"] + row["whatsapp_clicks"] + row["inquiries"] > 0
            )
            if advertiser.type == Advertiser.Type.OWNER:
                owners["count"] += 1
                for key in ("properties", "views", "phone_clicks", "whatsapp_clicks", "inquiries", "total_leads"):
                    owners[key] += row[key]
            else:
                rows.append(row)

        rows.sort(key=lambda r: (r["total_leads"], r["views"]), reverse=True)
        everyone = [*rows, owners]
        totals = {
            key: sum(r[key] for r in everyone)
            for key in ("properties", "views", "phone_clicks", "whatsapp_clicks", "inquiries")
        }
        # Encomendas: cada encomenda conta uma vez no total, não uma por anunciante que a recebeu.
        portal_ids = {a.portal_id for a in advertisers}
        totals["property_requests"] = sum(total for portal_id, total in requests_by_portal.items() if portal_id in portal_ids)
        totals["total_leads"] = (
            totals["phone_clicks"] + totals["whatsapp_clicks"] + totals["inquiries"] + totals["property_requests"]
        )
        totals["performance"] = round(totals["total_leads"] / totals["properties"] * 100, 2) if totals["properties"] else None
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "period_label": period_label(self.start, self.end),
            "rows": rows,
            "owners": owners,
            "totals": totals,
        }

    def advertisers(self):
        """
        Anunciantes publicados do recorte; com ``portal``, também os dos portais combinados a ele

        Returns:
            QuerySet de ``Advertiser`` com ``portal`` carregado
        """
        queryset = Advertiser.objects.alive().filter(is_published=True).select_related("portal")
        if self.portal is not None:
            portal_ids = [self.portal.pk, *self.portal.combined_portals.values_list("pk", flat=True)]
            queryset = queryset.filter(portal_id__in=portal_ids)
        return queryset.order_by("name")

    @staticmethod
    def _count_by_advertiser(queryset) -> dict:
        return dict(queryset.values("advertiser_id").annotate(total=Count("id")).values_list("advertiser_id", "total"))

    def _purged_views(self, ids) -> dict:
        """
        Visualizações dos meses do período que só existem condensados (``PropertyViewMonthly``)

        Mesma regra de ``AdvertiserStatsService._purged_months``: o ``condense_statistics
        --purge-views`` apaga meses inteiros do mais antigo para o mais novo, então todo mês
        anterior ao da visualização mais antiga guardada vem do total mensal.
        """
        months = []
        cursor = self.start.replace(day=1)
        while cursor <= self.end:
            months.append(cursor.strftime("%Y-%m"))
            cursor = _next_month(cursor)
        oldest = PropertyView.objects.order_by("created_at").values_list("created_at", flat=True).first()
        oldest_month = oldest.astimezone(STATS_TZ).strftime("%Y-%m") if oldest else None
        purged = [ym for ym in months if oldest_month is None or ym < oldest_month]
        if not purged:
            return {}
        return dict(
            PropertyViewMonthly.objects.filter(advertiser_id__in=ids, year_month__in=purged)
            .values("advertiser_id")
            .annotate(total=Sum("total_views"))
            .values_list("advertiser_id", "total")
        )

    # ------------------------------------------------------------------ envio
    def report_totals(self, advertiser) -> dict:
        """Totais do relatório de um anunciante (os mesmos do e-mail)."""
        return AdvertiserStatsService(advertiser).period(self.start, self.end, include_properties=False)

    def send_reports(self, advertiser_ids) -> dict:
        """
        Envia o relatório a cada anunciante (roda em segundo plano; cada envio vira um ``Dispatch``)

        Args:
            advertiser_ids: UUIDs escolhidos no admin

        Returns:
            dict com ``sent`` e ``failed``
        """
        label = period_label(self.start, self.end)
        heading = period_heading(self.start, self.end)
        sent = failed = 0
        for advertiser in Advertiser.objects.alive().filter(pk__in=advertiser_ids).select_related("portal").order_by("name"):
            if not has_real_email(advertiser):
                continue
            try:
                if send_monthly_report_email(advertiser, self.report_totals(advertiser), label, heading):
                    sent += 1
                else:
                    failed += 1
            except Exception:  # noqa: BLE001 - um anunciante com problema não para os outros
                failed += 1
                logger.exception("advertiser_stats: falha no relatório de %s", advertiser.pk)
        logger.info("advertiser_stats: relatórios %s: %s enviado(s), %s com falha", label, sent, failed)
        return {"sent": sent, "failed": failed}
