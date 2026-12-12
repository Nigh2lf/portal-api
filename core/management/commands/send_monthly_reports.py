"""send_monthly_reports — relatório mensal por e-mail aos anunciantes (legado: ``EstatisticaDispararRelatorio.php``).

Para cada anunciante publicado com "notificar por e-mail": imóveis, visualizações,
mensagens, telefonemas, WhatsApp, encomendas e total de oportunidades do mês.
O mês enviado fica registrado em ``ScheduledTaskRun`` (``relatorio_mensal:AAAA-MM``) e não
é enviado duas vezes sem ``--force``.

Atenção ao limite diário do plano da Brevo: são cerca de 600 anunciantes; use
``--limit`` e ``--offset`` para dividir o envio em dias, se for o caso.

    python manage.py send_monthly_reports --dry-run
    python manage.py send_monthly_reports                  # mês anterior
    python manage.py send_monthly_reports --month 2026-11
    python manage.py send_monthly_reports --advertiser 5 --advertiser 12 --force
"""

from __future__ import annotations

from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from advertiser.modules.stats.service import AdvertiserStatsService
from core.models import Advertiser, ScheduledTaskRun
from core.services.portal_emails import send_monthly_report_email

MONTHS = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)


def parse_month(value: str | None) -> date:
    if not value:
        first_this_month = timezone.localdate().replace(day=1)
        return (first_this_month - timedelta(days=1)).replace(day=1)
    try:
        year, month = (int(x) for x in value.split("-"))
        return date(year, month, 1)
    except ValueError as exc:
        raise CommandError("--month no formato AAAA-MM.") from exc


class Command(BaseCommand):
    help = "Envia o relatório mensal de estatísticas aos anunciantes publicados."

    def add_arguments(self, parser):
        parser.add_argument("--month", help="Mês AAAA-MM. Padrão: o mês anterior.")
        parser.add_argument(
            "--advertiser",
            action="append",
            default=[],
            help="Só estes anunciantes (UUID ou Id_Cliente do legado). Pode repetir.",
        )
        parser.add_argument("--limit", type=int, default=0, help="Envia no máximo N relatórios.")
        parser.add_argument("--offset", type=int, default=0, help="Pula os N primeiros (ordem alfabética).")
        parser.add_argument("--force", action="store_true", help="Envia mesmo que o mês já tenha sido enviado.")
        parser.add_argument("--dry-run", action="store_true", help="Calcula e lista, sem enviar.")

    def handle(self, *args, **options):
        start = parse_month(options["month"])
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        label = f"{MONTHS[start.month - 1]}/{start.year}"
        task_name = f"relatorio_mensal:{start:%Y-%m}"
        selected = options["advertiser"]
        # Envio parcial (anunciantes escolhidos ou fatiado com --limit/--offset) não trava nem marca o mês.
        partial = bool(selected or options["limit"] or options["offset"])

        already_sent = ScheduledTaskRun.objects.filter(name=task_name, status=ScheduledTaskRun.Status.SUCCESS)
        if not partial and not options["force"] and not options["dry_run"] and already_sent.exists():
            raise CommandError(f"O relatório de {label} já foi enviado. Use --force para reenviar.")

        advertisers = (
            Advertiser.objects.alive()
            .filter(is_published=True, notify_by_email=True)
            .exclude(Q(email="") | Q(email__endswith="@sem-email.local"))
            .select_related("portal")
            .order_by("name")
        )
        if selected:
            uuids = [a for a in selected if not a.isdigit()]
            legacy = [int(a) for a in selected if a.isdigit()]
            advertisers = advertisers.filter(Q(pk__in=uuids) | Q(legacy_id__in=legacy))
        advertisers = list(advertisers)[options["offset"]:]
        if options["limit"]:
            advertisers = advertisers[: options["limit"]]

        task = None
        if not options["dry_run"] and not partial:
            task = ScheduledTaskRun.objects.create(name=task_name, started_at=timezone.now())

        sent = failed = 0
        lines = []
        for advertiser in advertisers:
            totals = AdvertiserStatsService(advertiser).period(start, end, include_properties=False)
            line = (
                f"{advertiser.name} <{advertiser.email}>: {totals['views']} visualizações, "
                f"{totals['total_leads']} oportunidades"
            )
            if options["dry_run"]:
                self.stdout.write(line)
                continue
            if send_monthly_report_email(advertiser, totals, label):
                sent += 1
            else:
                failed += 1
                line += " (falhou)"
            lines.append(line)
            self.stdout.write(line)

        summary = f"{label}: {sent} enviado(s), {failed} com falha, {len(advertisers)} anunciante(s)"
        self.stdout.write(self.style.SUCCESS(summary))
        if task is not None:
            task.status = ScheduledTaskRun.Status.SUCCESS if sent and not failed else ScheduledTaskRun.Status.FAILED
            task.finished_at = timezone.now()
            task.details = "\n".join([summary, *lines])[:20000]
            task.save(update_fields=["status", "finished_at", "details", "updated_at"])
