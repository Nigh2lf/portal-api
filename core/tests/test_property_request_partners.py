"""Encomenda repassada aos parceiros pelo admin (``/property-requests/{id}/partners/`` e ``send-to-partners/``)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import (
    Advertiser,
    City,
    Dispatch,
    Menu,
    Permission,
    Plan,
    Portal,
    Profile,
    ProfilePermission,
    PropertyRequest,
    State,
    User,
    UserProfile,
)
from core.modules.advertiser_stats.service import AdvertiserStatsSummaryService
from core.modules.dispatch.service.dispatch_service import resend_dispatch
from core.services.email.base import EmailService, SendResult
from core.services.property_requests import requests_sent_to

BASE = "/api/v1/property-requests/"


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
    profile = Profile.objects.create(name=f"Encomendas {tag}")
    menu, _ = Menu.objects.get_or_create(view="property_request", defaults={"name": "property_request"})
    for kind in grants:
        perm, _ = Permission.objects.get_or_create(menu=menu, type=kind, defaults={"name": f"property_request {kind}"})
        ProfilePermission.objects.create(profile=profile, permission=perm)
    UserProfile.objects.create(user=user, profile=profile)
    client = APIClient()
    client.force_authenticate(user)
    return client, user


@pytest.fixture
def scenario(db):
    state = State.objects.create(name="Rio de Janeiro", code="RJ")
    petropolis = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    teresopolis = City.objects.create(state=state, name="Teresópolis", slug="teresopolis")

    def portal(slug, name, city):
        return Portal.objects.create(
            slug=slug, name=name, domain=f"{slug}.test", main_city=city,
            email=f"contato@{slug}.test", seo_title="t", seo_description="d",
        )

    petro = portal("petropolis", "Petrópolis Imóveis", petropolis)
    tere = portal("teresopolis", "Teresópolis Imóveis", teresopolis)
    serra = portal("serra", "Serra Imóveis", None)
    plan = Plan.objects.create(name="Básico", slug="basico", property_limit=100, photo_limit=10)

    def advertiser(portal_, name, receives=True, published=True, email=None):
        return Advertiser.objects.create(
            portal=portal_, plan=plan, type=Advertiser.Type.AGENCY, name=name, slug=name.lower(),
            email=email if email is not None else f"{name.lower()}@x.test",
            is_published=published, receives_property_requests=receives,
        )

    people = {
        "alfa": advertiser(petro, "Alfa"),
        "beta": advertiser(petro, "Beta", receives=False),
        "gama": advertiser(petro, "Gama", published=False),
        "delta": advertiser(petro, "Delta", email="delta@sem-email.local"),
        "tereza": advertiser(tere, "Tereza"),
        "serrana": advertiser(serra, "Serrana"),
    }
    request = PropertyRequest.objects.create(portal=tere, name="Caio", email="caio@v.test", purpose="SALE")
    return {"portal": tere, "request": request, **people}


def test_partners_lists_only_eligible_grouped_by_portal_city(scenario):
    client, _ = _client("READ")

    response = client.get(f"{BASE}{scenario['request'].pk}/partners/")

    assert response.status_code == 200, response.content
    data = response.json()["data"]
    # Portal da encomenda primeiro; os demais pela cidade (sem cidade = região).
    assert [g["city_name"] for g in data["groups"]] == ["Teresópolis", "Petrópolis", "Região Serrana do RJ"]
    assert [g["is_request_portal"] for g in data["groups"]] == [True, False, False]
    names = {g["city_name"]: [a["name"] for a in g["advertisers"]] for g in data["groups"]}
    assert names == {"Teresópolis": ["Tereza"], "Petrópolis": ["Alfa"], "Região Serrana do RJ": ["Serrana"]}
    assert data["sent_count"] == 0
    assert data["groups"][0]["advertisers"][0]["last_status"] is None


def test_send_to_partners_emails_chosen_eligible_ones(scenario, outbox, django_capture_on_commit_callbacks):
    client, _ = _client("READ", "CREATE")
    request = scenario["request"]
    chosen = [str(scenario["alfa"].pk), str(scenario["beta"].pk), str(scenario["tereza"].pk)]

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(f"{BASE}{request.pk}/send-to-partners/", {"advertisers": chosen}, format="json")

    assert response.status_code == 200, response.content
    assert response.json()["data"] == {"queued": 2, "skipped": 1}  # Beta não recebe encomendas
    assert sorted(m.to_email for m in outbox.messages) == ["alfa@x.test", "tereza@x.test"]
    assert all(m.reply_to == "caio@v.test" for m in outbox.messages)
    rows = Dispatch.objects.filter(kind="property_request_partner", source_id=request.pk)
    assert sorted(r.advertiser.name for r in rows) == ["Alfa", "Tereza"]
    assert all(r.status == "SENT" for r in rows)
    request.refresh_from_db()
    assert request.is_partner_broadcast is True

    data = client.get(f"{BASE}{request.pk}/partners/").json()["data"]
    assert data["sent_count"] == 2
    statuses = {a["name"]: a["last_status"] for g in data["groups"] for a in g["advertisers"]}
    assert statuses == {"Tereza": "SENT", "Alfa": "SENT", "Serrana": None}


def test_panel_and_stats_count_only_partners_who_received(scenario, outbox, django_capture_on_commit_callbacks):
    client, _ = _client("READ", "CREATE")
    request = scenario["request"]
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"{BASE}{request.pk}/send-to-partners/", {"advertisers": [str(scenario["alfa"].pk)]}, format="json")

    assert list(requests_sent_to(scenario["alfa"])) == [request]
    assert not requests_sent_to(scenario["tereza"]).exists()  # mesmo portal da encomenda, mas não foi escolhida

    today = timezone.localdate()
    summary = AdvertiserStatsSummaryService(today - timedelta(days=1), today + timedelta(days=1)).summary()
    by_name = {row["name"]: row["property_requests"] for row in summary["rows"]}
    assert by_name["Alfa"] == 1
    assert by_name["Tereza"] == 0
    assert summary["totals"]["property_requests"] == 1


def test_partner_dispatch_can_be_resent(scenario, outbox, django_capture_on_commit_callbacks):
    client, user = _client("READ", "CREATE")
    request = scenario["request"]
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"{BASE}{request.pk}/send-to-partners/", {"advertisers": [str(scenario["alfa"].pk)]}, format="json")
    dispatch = Dispatch.objects.get(kind="property_request_partner")

    resend_dispatch(dispatch, user)

    dispatch.refresh_from_db()
    assert dispatch.attempts == 2
    assert [m.to_email for m in outbox.messages] == ["alfa@x.test", "alfa@x.test"]


def test_send_needs_create_and_admin_cannot_create_requests(scenario):
    reader, _ = _client("READ")
    url = f"{BASE}{scenario['request'].pk}/send-to-partners/"
    assert reader.post(url, {"advertisers": [str(scenario["alfa"].pk)]}, format="json").status_code == 403

    writer, _ = _client("READ", "CREATE")
    assert writer.post(url, {"advertisers": []}, format="json").status_code == 400
    assert writer.post(BASE, {"name": "X"}, format="json").status_code == 405
