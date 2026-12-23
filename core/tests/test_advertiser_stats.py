"""Estatísticas por anunciante no admin (``/advertiser-stats/``): resumo, pré-visualização e envio."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from rest_framework.test import APIClient

from advertiser.modules.stats.service.stats_service import STATS_TZ
from core.models import (
    Advertiser,
    City,
    ContactChannel,
    Dispatch,
    Menu,
    Permission,
    Plan,
    Portal,
    Profile,
    ProfilePermission,
    Property,
    PropertyContactClick,
    PropertyInquiry,
    PropertyType,
    PropertyView,
    State,
    User,
    UserProfile,
)
from core.modules.advertiser_stats.service import (
    AdvertiserStatsSummaryService,
    period_heading,
    period_label,
)
from core.services.email.base import EmailService, SendResult

BASE = "/api/v1/advertiser-stats/"
NOV_START, NOV_END = date(2026, 11, 1), date(2026, 11, 30)


class FakeService(EmailService):
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return SendResult(True, message_id="<abc@brevo>")


@pytest.fixture
def outbox(mocker):
    service = FakeService()
    mocker.patch("core.services.services_emails.get_email_service", return_value=service)
    return service


def _client(*grants):
    tag = "-".join(grants).lower()
    user = User.objects.create_user(email=f"admin-{tag}@x.test", password="Strong#Pass1234")
    user.role = User.Role.ADMIN  # a rota é router_user=["ADMIN"]
    user.save(update_fields=["role"])
    profile = Profile.objects.create(name=f"Estatísticas {tag}")
    menu, _ = Menu.objects.get_or_create(view="advertiser_stats", defaults={"name": "advertiser_stats"})
    for kind in grants:
        perm, _ = Permission.objects.get_or_create(menu=menu, type=kind, defaults={"name": f"advertiser_stats {kind}"})
        ProfilePermission.objects.create(profile=profile, permission=perm)
    UserProfile.objects.create(user=user, profile=profile)
    client = APIClient()
    client.force_authenticate(user)
    return client


def _at(day: date, hour=12):
    return datetime(day.year, day.month, day.day, hour, tzinfo=STATS_TZ)


@pytest.fixture
def scenario(db):
    state = State.objects.create(name="Rio de Janeiro", code="RJ")
    city = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    portal = Portal.objects.create(
        slug="petropolis", name="Petrópolis Imóveis", domain="petropolis.test", main_city=city,
        email="contato@petropolis.test", seo_title="t", seo_description="d",
    )
    plan = Plan.objects.create(name="Básico", slug="basico", property_limit=100, photo_limit=10)
    kind = PropertyType.objects.create(name="Casa", slug="casa")

    def advertiser(name, type_=Advertiser.Type.AGENCY, email=None, published=True):
        return Advertiser.objects.create(
            portal=portal, plan=plan, type=type_, name=name, slug=name,
            email=email or f"{name}@x.test", is_published=published,
        )

    def properties(adv, count):
        for i in range(count):
            Property.objects.create(
                advertiser=adv, reference_code=f"{adv.slug}-{i}", slug=f"{adv.slug}-{i}", title="Casa",
                property_type=kind, city=city, status=Property.Status.PUBLISHED,
            )

    def event(model, adv, when, **extra):
        obj = model.objects.create(advertiser=adv, portal=portal, **extra)
        model.objects.filter(pk=obj.pk).update(created_at=when)

    alpha = advertiser("alpha")
    beta = advertiser("beta", email="beta@sem-email.local")
    owner = advertiser("owner", type_=Advertiser.Type.OWNER)
    advertiser("hidden", published=False)
    properties(alpha, 4)
    properties(beta, 2)
    properties(owner, 1)

    for _ in range(3):
        event(PropertyView, alpha, _at(date(2026, 11, 10)))
    event(PropertyContactClick, alpha, _at(date(2026, 11, 5)), channel=ContactChannel.PHONE)
    event(PropertyContactClick, alpha, _at(date(2026, 11, 30), hour=23), channel=ContactChannel.WHATSAPP)
    event(PropertyInquiry, alpha, _at(date(2026, 11, 20)), name="Maria", email="m@x.test", message="Oi")
    # Fora do período: 1º de dezembro, 0h de Brasília.
    event(PropertyContactClick, alpha, _at(date(2026, 12, 1), hour=0), channel=ContactChannel.PHONE)
    event(PropertyContactClick, beta, _at(date(2026, 11, 6)), channel=ContactChannel.PHONE)
    event(PropertyContactClick, owner, _at(date(2026, 11, 7)), channel=ContactChannel.WHATSAPP)
    return {"portal": portal, "alpha": alpha, "beta": beta, "owner": owner}


def test_summary_counts_each_advertiser_like_the_report(scenario):
    summary = AdvertiserStatsSummaryService(NOV_START, NOV_END).summary()

    assert summary["period_label"] == "Novembro/2026"
    rows = {r["name"]: r for r in summary["rows"]}
    assert set(rows) == {"alpha", "beta"}  # proprietário vai somado; não publicado fica de fora
    alpha = rows["alpha"]
    assert (alpha["properties"], alpha["views"], alpha["phone_clicks"], alpha["whatsapp_clicks"], alpha["inquiries"]) == (4, 3, 1, 1, 1)
    assert alpha["total_leads"] == 3
    assert alpha["performance"] == 75.0
    assert alpha["suggested"] is True
    # Sem e-mail real: não recebe relatório nem vem marcado.
    assert rows["beta"]["email"] == ""
    assert rows["beta"]["suggested"] is False
    assert summary["owners"]["count"] == 1
    assert summary["owners"]["whatsapp_clicks"] == 1
    assert summary["totals"]["total_leads"] == 5
    assert summary["totals"]["properties"] == 7

    # Os números da linha são os mesmos do e-mail.
    totals = AdvertiserStatsSummaryService(NOV_START, NOV_END).report_totals(scenario["alpha"])
    for key in ("properties", "views", "phone_clicks", "whatsapp_clicks", "inquiries", "total_leads"):
        assert totals[key] == alpha[key]


def test_period_label_and_heading():
    assert period_label(NOV_START, NOV_END) == "Novembro/2026"
    assert period_heading(NOV_START, NOV_END) == "Relatório mensal"
    assert period_label(date(2026, 12, 1), date(2026, 12, 22)) == "01/12/2026 a 22/12/2026"
    assert period_heading(date(2026, 12, 1), date(2026, 12, 22)) == "Relatório do período"


def test_list_and_preview_need_read(scenario, outbox):
    client = _client("READ")
    response = client.get(BASE, {"start": "2026-11-01", "end": "2026-11-30"})
    assert response.status_code == 200
    assert len(response.json()["data"]["rows"]) == 2

    response = client.get(f"{BASE}preview/", {"advertiser": scenario["alpha"].pk, "start": "2026-11-01", "end": "2026-11-30"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["subject"] == "Petrópolis Imóveis - Relatório Mensal alpha"
    assert data["to_email"] == "alpha@x.test"
    assert "Relatório mensal: alpha" in data["html"]
    assert outbox.messages == []  # pré-visualizar não envia


def test_send_needs_create_and_skips_advertisers_without_email(scenario, outbox, django_capture_on_commit_callbacks):
    payload = {"advertisers": [str(scenario["alpha"].pk), str(scenario["beta"].pk)], "start": "2026-12-01", "end": "2026-12-22"}
    assert _client("READ").post(BASE + "send/", payload, format="json").status_code == 403

    client = _client("READ", "CREATE")
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(BASE + "send/", payload, format="json")
    assert response.status_code == 200
    assert response.json()["data"] == {"queued": 1, "skipped": ["beta"]}
    assert [m.to_email for m in outbox.messages] == ["alpha@x.test"]
    assert outbox.messages[0].subject == "Petrópolis Imóveis - Relatório do período alpha"
    dispatch = Dispatch.objects.get(kind="monthly_report")
    assert dispatch.status == Dispatch.Status.SENT
