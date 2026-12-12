"""condense_statistics e send_monthly_reports; painel lendo meses já condensados."""

from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.utils import timezone

from advertiser.modules.stats.service import AdvertiserStatsService
from core.models import (
    Advertiser,
    City,
    ContactChannel,
    Plan,
    Portal,
    PropertyContactClick,
    PropertyView,
    PropertyViewMonthly,
    ScheduledTaskRun,
    State,
)
from core.services import portal_emails

TZ = ZoneInfo("America/Sao_Paulo")


@pytest.fixture
def advertiser(db):
    state = State.objects.create(code="RJ", name="Rio de Janeiro")
    city = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    portal = Portal.objects.create(
        slug="petropolis", name="Petrópolis Imóveis", domain="petropolis.test", main_city=city,
        email="contato@petropolis.test", seo_title="t", seo_description="d",
    )
    plan = Plan.objects.create(name="Básico", slug="basico", property_limit=10, photo_limit=10)
    return Advertiser.objects.create(
        portal=portal, plan=plan, type=Advertiser.Type.AGENCY, name="Imob", slug="imob",
        email="imob@x.test", is_published=True,
    )


def months_ago(n):
    start = timezone.now().astimezone(TZ).replace(day=15, hour=12, minute=0, second=0, microsecond=0)
    for _ in range(n):
        start = (start.replace(day=1) - timedelta(days=1)).replace(day=15)
    return start


def add_views(advertiser, when, count):
    for _ in range(count):
        view = PropertyView.objects.create(advertiser=advertiser, portal=advertiser.portal)
        PropertyView.objects.filter(pk=view.pk).update(created_at=when)


def test_condensa_e_apaga_visualizacoes_antigas_sem_perder_o_total(advertiser):
    old, recent = months_ago(5), months_ago(1)
    add_views(advertiser, old, 3)
    add_views(advertiser, recent, 2)
    click = PropertyContactClick.objects.create(advertiser=advertiser, portal=advertiser.portal, channel=ContactChannel.WHATSAPP)
    PropertyContactClick.objects.filter(pk=click.pk).update(created_at=old)

    call_command("condense_statistics", "--purge-views", "3")

    old_row = PropertyViewMonthly.objects.get(advertiser=advertiser, year_month=old.strftime("%Y-%m"))
    assert (old_row.total_views, old_row.whatsapp_clicks) == (3, 1)
    assert PropertyView.objects.count() == 2  # só o mês recente ficou
    assert PropertyContactClick.objects.count() == 1  # cliques não são apagados

    monthly = {m["year_month"]: m["views"] for m in AdvertiserStatsService(advertiser).monthly(7)}
    assert monthly[old.strftime("%Y-%m")] == 3
    assert monthly[recent.strftime("%Y-%m")] == 2
    period = AdvertiserStatsService(advertiser).period(old.date().replace(day=1), old.date(), include_properties=False)
    assert period["views"] == 3


def test_periodo_sem_visualizacoes_nao_puxa_o_mes_inteiro(advertiser):
    recent = months_ago(1)
    add_views(advertiser, recent, 4)
    call_command("condense_statistics")

    day_without_views = (recent - timedelta(days=10)).date()
    assert AdvertiserStatsService(advertiser).period(day_without_views, day_without_views)["views"] == 0


def test_relatorio_mensal_envia_uma_vez_por_mes(advertiser, mocker):
    send = mocker.patch.object(portal_emails, "send_template_email", return_value=True)
    month = months_ago(1).strftime("%Y-%m")

    call_command("send_monthly_reports", "--month", month)
    assert send.call_count == 1
    assert send.call_args.kwargs["to_email"] == "imob@x.test"
    assert ScheduledTaskRun.objects.filter(name=f"relatorio_mensal:{month}", status="SUCCESS").exists()

    with pytest.raises(Exception, match="já foi enviado"):
        call_command("send_monthly_reports", "--month", month)


def test_relatorio_mensal_dry_run_nao_envia(advertiser, mocker):
    send = mocker.patch.object(portal_emails, "send_template_email", return_value=True)
    call_command("send_monthly_reports", "--dry-run")
    send.assert_not_called()
