"""E-mails da importação XML: relatório da carga ao anunciante e resumo do lote à equipe.

Legado: ``Relatorio-Carga-Diaria.html`` (``xml/FuncoesFormatacao.php``), enviado a cada
carga noturna para o anunciante com ``NotificacaoEmail``, com cópia oculta para a equipe.
Aqui o relatório ao anunciante só sai com ``XML_IMPORT_ADVERTISER_REPORTS`` (o cron do
legado ainda manda o mesmo e-mail) e só nas cargas do cron; o resumo do lote vai para
``XML_IMPORT_REPORT_EMAIL``.
"""

from __future__ import annotations

import logging

from django.conf import settings

from core.models import RejectedProperty, XmlImportBatch, XmlImportError, XmlImportRun
from core.services.portal_emails import send_import_batch_summary_email, send_import_report_email

logger = logging.getLogger(__name__)

MAX_PROBLEMS = 100


def run_problems(run: XmlImportRun) -> list[dict]:
    """Imóveis do feed que ficaram fora do portal: ignorados nesta carga e rejeitados (moderação ou capa)."""
    problems = [
        {"code": e.property_reference_code or "-", "reason": e.message}
        for e in XmlImportError.objects.filter(run=run).exclude(property_reference_code="").order_by("property_reference_code")
    ]
    seen = {p["code"] for p in problems}
    for r in RejectedProperty.objects.filter(advertiser_id=run.advertiser_id).order_by("property_reference_code"):
        if r.property_reference_code not in seen:
            problems.append({"code": r.property_reference_code, "reason": r.reason or "Rejeitado pela moderação do portal."})
    return problems


def maybe_send_advertiser_report(run: XmlImportRun, batch: XmlImportBatch | None) -> bool:
    """
    Envia o relatório da carga ao anunciante, quando ligado e a carga veio do cron

    Returns:
        True se o e-mail foi aceito pelo provedor
    """
    if not getattr(settings, "XML_IMPORT_ADVERTISER_REPORTS", False):
        return False
    if batch is None or batch.origin != XmlImportBatch.Origin.CRON or run.status != XmlImportRun.Status.SUCCESS:
        return False
    advertiser = run.advertiser
    if not advertiser.notify_by_email or run.report_email_sent:
        return False
    try:
        problems = run_problems(run)
        sent = bool(
            send_import_report_email(run, problems[:MAX_PROBLEMS], max(0, len(problems) - MAX_PROBLEMS))
        )
    except Exception:  # noqa: BLE001 - relatório nunca derruba a importação
        logger.exception("xml_import: falha ao enviar o relatório de %s", advertiser.pk)
        return False
    if sent:
        XmlImportRun.objects.filter(pk=run.pk).update(report_email_sent=True)
    return sent


def send_batch_summary(batch: XmlImportBatch, summary: dict) -> None:
    """Resumo do lote para ``XML_IMPORT_REPORT_EMAIL`` (sem a variável, não faz nada)."""
    try:
        send_import_batch_summary_email(batch, summary)
    except Exception:  # noqa: BLE001
        logger.exception("xml_import: falha ao enviar o resumo do lote %s", batch.pk)
