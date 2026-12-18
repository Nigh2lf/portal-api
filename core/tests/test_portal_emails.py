"""Cada e-mail dos portais renderiza com a marca do portal (sem chamar a Brevo)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.utils import timezone

from core.models import (
    Advertiser,
    AdvertiserLead,
    City,
    ContactMessage,
    Plan,
    Portal,
    PropertyRequest,
    RejectedProperty,
    State,
    User,
    XmlImportBatch,
    XmlImportRun,
)
from core.services import portal_emails
from core.services.email.base import EmailService


class CapturingService(EmailService):
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return True


@pytest.fixture
def outbox(mocker):
    service = CapturingService()
    mocker.patch("core.services.services_emails.get_email_service", return_value=service)
    return service.messages


@pytest.fixture
def advertiser(db):
    state = State.objects.create(code="RJ", name="Rio de Janeiro")
    city = City.objects.create(state=state, name="Teresópolis", slug="teresopolis")
    portal = Portal.objects.create(
        slug="teresopolis", name="Teresópolis Imóveis", domain="teresopolis.test", main_city=city,
        email="contato@teresopolis.test", seo_title="t", seo_description="d",
    )
    plan = Plan.objects.create(name="Plano Ouro", slug="ouro", property_limit=10, photo_limit=10, monthly_price=Decimal("99"))
    user = User.objects.create_user(email="imob@x.test", password="X")
    return Advertiser.objects.create(
        user=user, portal=portal, plan=plan, type=Advertiser.Type.AGENCY, name="Imob & Cia", slug="imob",
        email="imob@x.test", is_published=False, receives_property_requests=True, coupon="SERRA10",
    )


def test_all_emails_render(outbox, advertiser):
    portal = advertiser.portal
    msg = ContactMessage.objects.create(portal=portal, name="Bia", email="bia@v.test", subject="Oi", message="Linha 1\nLinha 2")
    req = PropertyRequest.objects.create(
        portal=portal, name="Caio", email="caio@v.test", purpose="RENT", min_price=Decimal("1500"),
        max_price=Decimal("3000.50"), is_in_condominium=True, funding="CASH", is_partner_broadcast=True,
    )
    lead = AdvertiserLead.objects.create(portal=portal, name="Dora", email="dora@v.test", company="Dora Imóveis")

    assert portal_emails.send_contact_message_email(msg.pk) == 1
    # Só o portal: o anunciante do teste ainda não está publicado, então não recebe como parceiro.
    assert portal_emails.send_property_request_emails(req.pk) == 1
    assert portal_emails.send_advertiser_lead_email(lead.pk) == 1
    assert portal_emails.send_advertiser_welcome_emails(advertiser.pk) == 2
    assert portal_emails.send_password_changed_email(advertiser.user_id) == 1

    totals = {"properties": 12, "views": 1234, "inquiries": 3, "phone_clicks": 4, "whatsapp_clicks": 5,
              "property_requests": 1, "total_leads": 13}
    assert portal_emails.send_monthly_report_email(advertiser, totals, "Novembro/2026") == 1

    batch = XmlImportBatch.objects.create(origin=XmlImportBatch.Origin.CRON, status=XmlImportBatch.Status.PARTIAL,
                                          started_at=timezone.now(), error_message="Imob: Falha no download: timed out")
    run = XmlImportRun.objects.create(advertiser=advertiser, batch=batch, started_at=timezone.now(), finished_at=timezone.now(),
                                      total_properties=10, valid_properties=9, invalid_properties=1)
    RejectedProperty.objects.create(advertiser=advertiser, property_reference_code="X1", reason="Foto de capa indisponível")
    assert portal_emails.send_import_report_email(run, [{"code": "X1", "reason": "Foto de capa indisponível"}]) == 1

    htmls = "\n".join(m.html_content for m in outbox)
    assert all(m.sender_name == "Teresópolis Imóveis" for m in outbox)
    assert all(m.sender_email == "no-reply@teresopolis.test" for m in outbox)
    assert "Linha 1<br>Linha 2" in htmls
    assert "R$ 1.500,00 a R$ 3.000,50" in htmls
    assert "Imob &amp; Cia" in htmls  # escapado
    assert "1.234" in htmls
    assert "Foto de capa indisponível" in htmls
    assert "Teresópolis/RJ" in htmls  # região no e-mail de boas-vindas
    assert "Aguardando ativação do plano" in htmls


def test_new_advertiser_notice_goes_to_signup_email(outbox, advertiser):
    portal_emails.send_advertiser_welcome_emails(advertiser.pk)
    assert [m.to_email for m in outbox] == ["imob@x.test", "contato@teresopolis.test"]

    outbox.clear()
    Portal.objects.filter(pk=advertiser.portal_id).update(signup_notification_email="cadastros@teresopolis.test")
    portal_emails.send_advertiser_welcome_emails(advertiser.pk)
    assert [m.to_email for m in outbox] == ["imob@x.test", "cadastros@teresopolis.test"]


def test_batch_emails_only_with_recipient(outbox, advertiser):
    batch = XmlImportBatch.objects.create(origin=XmlImportBatch.Origin.CRON, status=XmlImportBatch.Status.SUCCESS, started_at=timezone.now())
    rows = [{"name": "Imob & Cia", "status": "FAILED", "status_label": "Falhou", "has_counts": False, "note": "Falha no download"}]

    assert portal_emails.send_import_batch_summary_email(batch, {}, rows, "") == 0
    assert portal_emails.send_import_batch_started_email(batch, "", ["Imob & Cia"]) == 0
    assert portal_emails.send_import_batch_summary_email(batch, {}, rows, "equipe@x.test") == 1
    assert portal_emails.send_import_batch_started_email(batch, "equipe@x.test", ["Imob & Cia"]) == 1
    assert [m.to_email for m in outbox] == ["equipe@x.test", "equipe@x.test"]
    assert "Imob &amp; Cia" in outbox[0].html_content
    assert "Falha no download" in outbox[0].html_content


@pytest.mark.parametrize(
    ("domain", "expected"),
    [
        ("serraimoveis.com", "no-reply@serraimoveis.com"),
        ("www.serraimoveis.com", "no-reply@serraimoveis.com"),
        ("https://www.PetropolisImoveis.com.br/", "no-reply@petropolisimoveis.com.br"),
        ("http://teresopolisimoveis.com.br:443/cadastro?x=1", "no-reply@teresopolisimoveis.com.br"),
        (" juizdeforaimoveis.com.br. ", "no-reply@juizdeforaimoveis.com.br"),
        ("localhost", ""),
        ("", ""),
    ],
)
def test_sender_address_uses_main_domain(advertiser, domain, expected):
    portal = advertiser.portal
    portal.domain = domain
    assert portal_emails.portal_sender_address(portal) == expected
    sender = portal_emails.portal_sender(portal)
    assert sender.get("sender_email", "") == expected
    assert sender["sender_name"] == portal.name
