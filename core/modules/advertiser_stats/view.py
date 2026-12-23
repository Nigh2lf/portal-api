from django.db import transaction
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.models import Advertiser
from core.modules.advertiser_stats.serializer import (
    AdvertiserReportPreviewQuerySerializer,
    AdvertiserReportSendSerializer,
    AdvertiserStatsQuerySerializer,
)
from core.modules.advertiser_stats.service import (
    AdvertiserStatsSummaryService,
    period_heading,
    period_label,
)
from core.modules.advertiser_stats.service.advertiser_stats_service import has_real_email
from core.services.background_tasks import run_after_commit
from core.services.portal_emails import monthly_report_message, render_report_preview


class AdvertiserStatsViewSet(BaseViewSet):
    view_name = "advertiser_stats"
    router_user = ["ADMIN"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]

    def list(self, request):
        """
        Resumo de cada anunciante publicado no período (`start`, `end`, `portal`)

        Returns:
            envelope com `{start, end, period_label, rows[], owners, totals}` (ver docs/index.md)
        """
        query = AdvertiserStatsQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        return envelope_success(data=AdvertiserStatsSummaryService(**query.validated_data).summary())

    @action(detail=False, methods=["get"], url_path="preview")
    def preview(self, request):
        """
        O e-mail de relatório de um anunciante, como ele vai receber, sem enviar (`advertiser`, `start`, `end`)

        Returns:
            envelope com `{to_email, to_name, subject, html, can_send}`
        """
        query = AdvertiserReportPreviewQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        advertiser = query.validated_data["advertiser"]
        start, end = query.validated_data["start"], query.validated_data["end"]
        totals = AdvertiserStatsSummaryService(start, end).report_totals(advertiser)
        message = monthly_report_message(advertiser, totals, period_label(start, end), period_heading(start, end))
        return envelope_success(
            data={
                "to_email": message["to_email"] if has_real_email(advertiser) else "",
                "to_name": message["to_name"],
                "subject": message["subject"],
                "html": render_report_preview(advertiser, message),
                "can_send": has_real_email(advertiser),
            }
        )

    @action(detail=False, methods=["post"], url_path="send")
    @transaction.atomic
    def send(self, request):
        """
        Envia o relatório aos anunciantes escolhidos, em segundo plano (`advertisers[]`, `start`, `end`)

        Anunciante sem e-mail real fica de fora. Cada envio aparece em Disparos.

        Returns:
            envelope com `{queued, skipped[]}`
        """
        serializer = AdvertiserReportSendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        chosen = list(Advertiser.objects.alive().filter(pk__in=data["advertisers"]).only("id", "name", "email"))
        queued = [a.pk for a in chosen if has_real_email(a)]
        skipped = [a.name for a in chosen if not has_real_email(a)]
        if queued:
            service = AdvertiserStatsSummaryService(data["start"], data["end"])
            run_after_commit(service.send_reports, queued)
        message = f"{len(queued)} relatório(s) na fila de envio."
        if skipped:
            message += f" {len(skipped)} sem e-mail ficaram de fora."
        return envelope_success(data={"queued": len(queued), "skipped": skipped}, message=message)
