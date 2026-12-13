"""Auditoria dos leads: disparos (e-mail e CRM), tentativas barradas, origem e exclusão lógica."""

from __future__ import annotations

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import (
    Advertiser,
    AdvertiserIntegration,
    BlockedSender,
    City,
    ContactMessage,
    Dispatch,
    Menu,
    Permission,
    Plan,
    Portal,
    PortalCity,
    Profile,
    ProfilePermission,
    Property,
    PropertyInquiry,
    PropertyType,
    RejectedSubmission,
    State,
    UserProfile,
)
from core.services import portal_emails
from core.services.dispatch_log import REGISTER, DispatchRun
from core.services.email.base import EmailService, SendResult
from public.services import recaptcha

BASE = "/api/v1/public/portals/petropolis"


class FakeService(EmailService):
    def __init__(self, ok=True):
        self.ok = ok
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return SendResult(True, message_id="<abc@brevo>") if self.ok else SendResult(False, error="Brevo HTTP 401")


@pytest.fixture
def outbox(mocker):
    service = FakeService()
    mocker.patch("core.services.services_emails.get_email_service", return_value=service)
    return service


@pytest.fixture
def portal(db):
    state = State.objects.create(code="RJ", name="Rio de Janeiro")
    city = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    portal = Portal.objects.create(
        slug="petropolis", name="Petrópolis Imóveis", domain="petropolis.test", main_city=city,
        email="contato@petropolis.test", seo_title="t", seo_description="d",
    )
    PortalCity.objects.create(portal=portal, city=city)
    return portal


def make_advertiser(portal, name, receives=False):
    plan, _ = Plan.objects.get_or_create(slug="basico", defaults={"name": "Básico", "property_limit": 10, "photo_limit": 10})
    return Advertiser.objects.create(
        portal=portal, plan=plan, type=Advertiser.Type.AGENCY, name=name, slug=name.lower(),
        email=f"{name.lower()}@x.test", is_published=True, receives_property_requests=receives,
    )


@pytest.fixture
def listed_property(portal):
    return Property.objects.create(
        advertiser=make_advertiser(portal, "Imob"), reference_code="AB12", slug="casa-ab12", title="Casa",
        property_type=PropertyType.objects.create(name="Casa", slug="casa"), city=portal.main_city,
        sale_price=100000, status=Property.Status.PUBLISHED, published_at=timezone.now(),
    )


@pytest.fixture
def admin_api(admin_user):
    profile = Profile.objects.create(name="Admin")
    for view in ("dispatch", "contact_message", "rejected_submission", "property_contact_click"):
        menu = Menu.objects.create(name=view, view=view)
        for kind in ("READ", "CREATE", "DELETE"):
            perm = Permission.objects.create(menu=menu, name=f"{view} {kind}", type=kind)
            ProfilePermission.objects.create(profile=profile, permission=perm)
    UserProfile.objects.create(user=admin_user, profile=profile)
    client = APIClient()
    client.force_authenticate(admin_user)
    return client


def post_contact(api_client, **extra):
    return api_client.post(
        f"{BASE}/contact-messages/",
        {"name": "Bia", "email": "bia@v.test", "subject": "Dúvida", "message": "Oi", **extra},
        format="json",
        HTTP_REFERER="https://petropolis.test/contato",
        HTTP_USER_AGENT="Mozilla/5.0 (iPhone) Mobile Safari",
    )


def test_contato_grava_disparo_enviado_e_origem(api_client, portal, outbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert post_contact(api_client).status_code == 201

    message = ContactMessage.objects.get()
    assert (message.referer, message.is_mobile, message.recaptcha_status) == ("https://petropolis.test/contato", True, "DISABLED")
    dispatch = Dispatch.objects.get()
    assert (dispatch.channel, dispatch.kind, dispatch.status) == ("EMAIL", "contact", "SENT")
    assert (dispatch.source_type, dispatch.source_id) == ("contact_message", message.pk)
    assert dispatch.recipient == "contato@petropolis.test"
    assert dispatch.reply_to == "bia@v.test"
    assert dispatch.provider_message_id == "<abc@brevo>"
    assert dispatch.attempts == 1
    assert dispatch.sent_at is not None


def test_disparo_fica_pendente_ate_a_entrega_e_falha_fica_registrada(portal, mocker):
    message = ContactMessage.objects.create(portal=portal, name="Bia", email="bia@v.test", message="Oi")
    service = FakeService(ok=False)
    mocker.patch("core.services.services_emails.get_email_service", return_value=service)

    portal_emails.send_contact_message_email(message.pk, run=DispatchRun(mode=REGISTER))
    assert Dispatch.objects.get().status == "PENDING"
    assert service.messages == []

    assert portal_emails.send_contact_message_email(message.pk) == 0
    dispatch = Dispatch.objects.get()
    assert (dispatch.status, dispatch.attempts, dispatch.response) == ("FAILED", 1, "Brevo HTTP 401")


def test_encomenda_parceiro_registra_cada_destinatario(api_client, portal, outbox, django_capture_on_commit_callbacks):
    alfa = make_advertiser(portal, "Alfa", receives=True)
    make_advertiser(portal, "Beta", receives=True)

    with django_capture_on_commit_callbacks(execute=True):
        r = api_client.post(
            f"{BASE}/property-requests/",
            {"name": "Caio", "email": "caio@v.test", "purpose": "SALE", "is_partner_broadcast": True},
            format="json",
        )

    assert r.status_code == 201, r.content
    rows = {d.recipient: d for d in Dispatch.objects.all()}
    assert sorted(rows) == ["alfa@x.test", "beta@x.test", "contato@petropolis.test"]
    assert rows["alfa@x.test"].kind == "property_request_partner"
    assert rows["alfa@x.test"].advertiser_id == alfa.pk
    assert all(d.status == "SENT" for d in rows.values())


def test_vista_e_email_da_mensagem_ficam_ligados_ao_lead(api_client, listed_property, outbox, mocker, django_capture_on_commit_callbacks):
    AdvertiserIntegration.objects.create(
        advertiser=listed_property.advertiser, vista_api_url="http://imob.vista.test", vista_customer_key="k" * 32
    )
    response = mocker.MagicMock(status=200)
    response.read.return_value = b'{"status": 400, "message": "chave invalida"}'
    mocker.patch("core.services.services_vista.urllib.request.urlopen").return_value.__enter__.return_value = response

    with django_capture_on_commit_callbacks(execute=True):
        r = api_client.post(
            f"{BASE}/properties/inquiries/",
            {"property": str(listed_property.pk), "name": "Lia", "email": "lia@v.test", "message": "Quero visitar"},
            format="json",
        )

    assert r.status_code == 201, r.content
    inquiry = PropertyInquiry.objects.get()
    rows = {d.channel: d for d in Dispatch.objects.filter(source_type="property_inquiry", source_id=inquiry.pk)}
    assert rows["EMAIL"].status == "SENT"
    assert rows["EMAIL"].cc == ["contato@petropolis.test"]
    assert rows["CRM"].status == "FAILED"
    assert rows["CRM"].recipient == "http://imob.vista.test/lead"
    assert "chave invalida" in rows["CRM"].response
    assert "k" * 32 not in rows["CRM"].request_payload


def test_tentativas_barradas_ficam_registradas(api_client, portal, settings, mocker):
    BlockedSender.objects.create(email="spam@v.test")
    assert post_contact(api_client, email="spam@v.test").status_code == 403

    settings.RECAPTCHA_SECRET_KEY = "segredo"
    assert post_contact(api_client).status_code == 400
    mocker.patch.object(recaptcha, "_query_google", return_value={"success": True, "score": 0.1, "action": "contato"})
    assert post_contact(api_client, recaptcha_token="t").status_code == 400

    assert not ContactMessage.objects.exists()
    rows = list(RejectedSubmission.objects.order_by("created_at"))
    assert [r.reason for r in rows] == ["BLOCKED_SENDER", "RECAPTCHA_MISSING", "RECAPTCHA_FAILED"]
    assert rows[2].recaptcha_score == 0.1
    assert rows[2].form == "contact"
    assert rows[0].referer == "https://petropolis.test/contato"


def test_recaptcha_aprovado_e_nao_verificado_ficam_no_lead(api_client, portal, settings, mocker):
    settings.RECAPTCHA_SECRET_KEY = "segredo"
    mocker.patch.object(recaptcha, "_query_google", side_effect=[{"success": True, "score": 0.9, "action": "contato"}, None])

    for _ in range(2):
        assert post_contact(api_client, recaptcha_token="t").status_code == 201

    status = list(ContactMessage.objects.order_by("created_at").values_list("recaptcha_status", "recaptcha_score"))
    assert status == [("APPROVED", 0.9), ("UNVERIFIED", None)]


def test_reenvio_pelo_admin_refaz_so_a_linha(admin_api, admin_user, portal, mocker):
    message = ContactMessage.objects.create(portal=portal, name="Bia", email="bia@v.test", message="Oi")
    mocker.patch("core.services.services_emails.get_email_service", return_value=FakeService(ok=False))
    portal_emails.send_contact_message_email(message.pk)
    dispatch = Dispatch.objects.get()

    listing = admin_api.get(f"/api/v1/dispatches/?source_type=contact_message&source_id={message.pk}")
    assert listing.json()["data"]["results"][0]["can_resend"] is True

    mocker.patch("core.services.services_emails.get_email_service", return_value=FakeService(ok=True))
    r = admin_api.post(f"/api/v1/dispatches/{dispatch.pk}/resend/")

    assert r.status_code == 200, r.content
    assert Dispatch.objects.count() == 1
    dispatch.refresh_from_db()
    assert (dispatch.status, dispatch.attempts, dispatch.updated_by_id) == ("SENT", 2, admin_user.pk)
    assert admin_api.post("/api/v1/dispatches/", {}, format="json").status_code == 405


def test_reenvio_recusado_sem_origem(admin_api, portal):
    report = Dispatch.objects.create(channel="EMAIL", kind="monthly_report", recipient="a@x.test", status="FAILED")
    orphan = Dispatch.objects.create(
        channel="EMAIL", kind="contact", recipient="a@x.test", status="FAILED",
        source_type="contact_message", source_id="00000000-0000-0000-0000-000000000001",
    )

    assert admin_api.post(f"/api/v1/dispatches/{report.pk}/resend/").status_code == 400
    assert admin_api.post(f"/api/v1/dispatches/{orphan.pk}/resend/").status_code == 400


def test_webhook_da_brevo_atualiza_a_entrega(api_client, portal, settings):
    dispatch = Dispatch.objects.create(
        channel="EMAIL", kind="contact", recipient="contato@petropolis.test", status="SENT", provider_message_id="<abc@brevo>"
    )
    url = "/api/v1/public/webhooks/brevo/"
    event = {"event": "delivered", "email": "contato@petropolis.test", "message-id": "<abc@brevo>", "ts_event": 1765540000}

    assert api_client.post(url, event, format="json").status_code == 404
    settings.BREVO_WEBHOOK_SECRET = "s3gr3do"
    assert api_client.post(f"{url}?token=errado", event, format="json").status_code == 403
    assert api_client.post(f"{url}?token=s3gr3do", event, format="json").json()["data"] == {"updated": 1}
    bounce = {**event, "event": "hard_bounce", "reason": "mailbox full"}
    assert api_client.post(url, bounce, format="json", HTTP_AUTHORIZATION="Bearer s3gr3do").status_code == 200
    api_client.post(f"{url}?token=s3gr3do", event, format="json")

    dispatch.refresh_from_db()
    assert (dispatch.delivery_event, dispatch.delivery_detail) == ("hard_bounce", "mailbox full")


def test_excluir_lead_no_admin_e_exclusao_logica(admin_api, admin_user, portal):
    message = ContactMessage.objects.create(portal=portal, name="Bia", email="bia@v.test", message="Oi")
    url = f"/api/v1/contact-messages/{message.pk}/"

    assert admin_api.delete(url).status_code in (200, 204)

    message.refresh_from_db()
    assert message.deleted_at is not None
    assert message.deleted_by_id == admin_user.pk
    assert admin_api.get("/api/v1/contact-messages/").json()["data"]["count"] == 0
    assert admin_api.get("/api/v1/contact-messages/?deleted=true").json()["data"]["count"] == 1
    assert admin_api.get(url).json()["data"]["deleted_by_email"] == admin_user.email
    assert admin_api.delete(url).status_code == 404


def test_listas_de_auditoria_no_admin(admin_api, portal):
    RejectedSubmission.objects.create(portal=portal, form="contact", reason="BLOCKED_SENDER", email="spam@v.test")

    assert admin_api.get("/api/v1/rejected-submissions/?reason=BLOCKED_SENDER").json()["data"]["count"] == 1
    assert admin_api.get("/api/v1/property-contact-clicks/").status_code == 200
    assert admin_api.get("/api/v1/dispatches/?status=PENDING").status_code == 200
