"""E-mails da importação XML: relatório da carga ao anunciante e avisos do lote à equipe.

Legado: ``Relatorio-Carga-Diaria.html`` (``xml/FuncoesFormatacao.php``), enviado a cada
carga noturna para o anunciante com ``NotificacaoEmail``, com cópia oculta para a equipe.
Aqui o relatório ao anunciante só sai com ``XML_IMPORT_ADVERTISER_REPORTS`` (o cron do
legado ainda manda o mesmo e-mail) e só nas cargas do cron.

Início e fim de cada lote (painel, cron ou comando) vão para o e-mail das Configurações
gerais (``GeneralSettings``), quando o envio está ligado lá.
"""

from __future__ import annotations

import logging

from django.conf import settings

from core.models import (
    Advertiser,
    GeneralSettings,
    RejectedProperty,
    XmlImportBatch,
    XmlImportError,
    XmlImportRun,
)
from core.services.portal_emails import (
    send_import_batch_started_email,
    send_import_batch_summary_email,
    send_import_report_email,
)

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


def notify_email() -> str:
    """E-mail dos avisos do lote nas Configurações gerais; vazio quando o envio está desligado."""
    config = GeneralSettings.load()
    if not config.xml_import_notify_enabled:
        return ""
    return config.xml_import_notify_email.strip()


def batch_advertiser_rows(batch: XmlImportBatch, results: dict | None = None) -> list[dict]:
    """
    Uma linha por anunciante do lote, para o e-mail do fim

    Args:
        batch: lote encerrado (as execuções de todos os anunciantes já existem)
        results: retorno de ``import_advertiser`` por UUID (texto) do anunciante, quando houver

    Returns:
        [{name, status, status_label, total, created, changed, deleted, ignored, rejected, has_counts, note}]
    """
    results = results or {}
    rows = []
    for run in batch.runs.select_related("advertiser").order_by("advertiser__name"):
        result = results.get(str(run.advertiser_id))
        note = run.error_message
        if result is None and run.status == XmlImportRun.Status.SUCCESS:
            note = (
                f"No XML {run.total_properties}, válidos {run.valid_properties}, "
                f"inválidos {run.invalid_properties}."
            )
        rows.append(
            {
                "name": run.advertiser.name,
                "status": run.status,
                "status_label": run.get_status_display(),
                "has_counts": result is not None,
                "total": (result or {}).get("total_feed", 0),
                "created": (result or {}).get("novos", 0),
                "changed": (result or {}).get("alterados", 0),
                "deleted": (result or {}).get("excluidos", 0),
                "ignored": (result or {}).get("ignorados", 0),
                "rejected": (result or {}).get("rejeitados_sem_foto", 0),
                "note": note,
            }
        )
    return rows


def send_batch_started(batch: XmlImportBatch) -> None:
    """Avisa que o lote começou, com a fila de anunciantes (sem destino configurado, não faz nada)."""
    try:
        to_email = notify_email()
        if not to_email:
            return
        names = {
            str(pk): name
            for pk, name in Advertiser.objects.filter(pk__in=batch.advertiser_ids).values_list(
                "pk", "name"
            )
        }
        ordered = [names[i] for i in batch.advertiser_ids if i in names]
        send_import_batch_started_email(batch, to_email, ordered)
    except Exception:  # noqa: BLE001 - aviso nunca derruba a importação
        logger.exception("xml_import: falha ao avisar o início do lote %s", batch.pk)


def send_batch_summary(batch: XmlImportBatch, summary: dict, results: dict | None = None) -> None:
    """Resumo do lote ao terminar, por anunciante (sem destino configurado, não faz nada)."""
    try:
        to_email = notify_email()
        if not to_email:
            return
        batch.refresh_from_db()
        send_import_batch_summary_email(
            batch, summary, batch_advertiser_rows(batch, results), to_email
        )
    except Exception:  # noqa: BLE001 - aviso nunca derruba a importação
        logger.exception("xml_import: falha ao enviar o resumo do lote %s", batch.pk)
