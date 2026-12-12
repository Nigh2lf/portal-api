"""Formulários públicos: e-mails, reCAPTCHA, IP do visitante e CRM Vista."""

from __future__ import annotations

import pytest
from django.utils import timezone

from core.models import (
    Advertiser,
    AdvertiserIntegration,
    City,
    IntegrationLog,
    Plan,
    Portal,
    PortalCity,
    Property,
    PropertyInquiry,
    PropertyType,
    State,
)
from core.services import portal_emails
from public.services import recaptcha

BASE = "/api/v1/public/portals/petropolis"


@pytest.fixture
def portal(db):
    state = State.objects.create(code="RJ", name="Rio de Janeiro")
    city = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    portal = Portal.objects.create(
        slug="petropolis", name="Petrópolis Imóveis", domain="petropolis.test",
        extra_domains=["homolog.petropolis.test"], main_city=city,
        email="contato@petropolis.test", seo_title="t", seo_description="d",
    )
    PortalCity.objects.create(portal=portal, city=city)
    return portal


def make_advertiser(portal, name, receives=False, published=True):
    plan, _ = Plan.objects.get_or_create(slug="basico", defaults={"name": "Básico", "property_limit": 10, "photo_limit": 10})
    return Advertiser.objects.create(
        portal=portal, plan=plan, type=Advertiser.Type.AGENCY, name=name, slug=name.lower(),
        email=f"{name.lower()}@x.test", is_published=published, receives_property_requests=receives,
    )


@pytest.fixture
def sent(mocker):
    """Captura os envios em vez de chamar a Brevo."""
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return True

    mocker.patch.object(portal_emails, "send_template_email", side_effect=fake)
    return calls


def test_fale_conosco_envia_ao_portal_com_resposta_ao_visitante(api_client, portal, sent, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = api_client.post(
            f"{BASE}/contact-messages/",
            {"name": "Bia", "email": "bia@v.test", "subject": "Dúvida", "message": "Oi"},
            format="json",
        )

    assert r.status_code == 201, r.content
    assert len(sent) == 1
    assert sent[0]["to_email"] == "contato@petropolis.test"
    assert sent[0]["reply_to"] == "bia@v.test"
    assert sent[0]["subject"] == "[Contato Site] - Dúvida"
    assert sent[0]["sender_name"] == "Petrópolis Imóveis"


def test_encomenda_parceiro_vai_a_cada_anunciante_que_recebe(api_client, portal, sent, django_capture_on_commit_callbacks):
    make_advertiser(portal, "Alfa", receives=True)
    make_advertiser(portal, "Beta", receives=True)
    make_advertiser(portal, "Gama", receives=False)
    make_advertiser(portal, "Delta", receives=True, published=False)

    with django_capture_on_commit_callbacks(execute=True):
        r = api_client.post(
            f"{BASE}/property-requests/",
            {"name": "Caio", "email": "caio@v.test", "purpose": "SALE", "is_partner_broadcast": True},
            format="json",
        )

    assert r.status_code == 201, r.content
    assert sorted(c["to_email"] for c in sent) == ["alfa@x.test", "beta@x.test", "contato@petropolis.test"]
    assert all(c["reply_to"] == "caio@v.test" for c in sent)


def test_recaptcha_reprovado_barra_o_envio(api_client, portal, settings, mocker):
    settings.RECAPTCHA_SECRET_KEY = "segredo"
    mocker.patch.object(recaptcha, "_query_google", return_value={"success": True, "score": 0.1, "action": "contato"})

    r = api_client.post(
        f"{BASE}/contact-messages/",
        {"name": "Bot", "email": "bot@v.test", "message": "spam", "recaptcha_token": "t"},
        format="json",
    )

    assert r.status_code == 400
    assert "recaptcha_token" in r.json()["error"]


def test_recaptcha_sem_token_com_segredo_configurado(api_client, portal, settings):
    settings.RECAPTCHA_SECRET_KEY = "segredo"

    r = api_client.post(f"{BASE}/contact-messages/", {"name": "X", "email": "x@v.test", "message": "oi"}, format="json")

    assert r.status_code == 400


def test_recaptcha_aprovado_e_google_fora_do_ar_deixam_passar(api_client, portal, settings, mocker):
    settings.RECAPTCHA_SECRET_KEY = "segredo"
    mocker.patch.object(recaptcha, "_query_google", side_effect=[{"success": True, "score": 0.9, "action": "contato"}, None])

    for _ in range(2):
        r = api_client.post(
            f"{BASE}/contact-messages/",
            {"name": "Ana", "email": "ana@v.test", "message": "oi", "recaptcha_token": "t"},
            format="json",
        )
        assert r.status_code == 201, r.content


@pytest.fixture
def listed_property(portal):
    advertiser = make_advertiser(portal, "Imob")
    return Property.objects.create(
        advertiser=advertiser, reference_code="AB12", slug="casa-ab12", title="Casa no Valparaíso",
        property_type=PropertyType.objects.create(name="Casa", slug="casa"), city=portal.main_city,
        sale_price=100000, status=Property.Status.PUBLISHED, published_at=timezone.now(),
    )


def test_fale_com_o_anunciante_envia_ao_anunciante_com_copia_e_vai_ao_vista(
    api_client, listed_property, sent, mocker, django_capture_on_commit_callbacks
):
    AdvertiserIntegration.objects.create(
        advertiser=listed_property.advertiser, vista_api_url="http://imob-rest.vistahost.com.br", vista_customer_key="k" * 32
    )
    response = mocker.MagicMock(status=200)
    response.read.return_value = b'{"status": 200, "message": "ok"}'
    urlopen = mocker.patch("core.services.services_vista.urllib.request.urlopen")
    urlopen.return_value.__enter__.return_value = response

    with django_capture_on_commit_callbacks(execute=True):
        r = api_client.post(
            f"{BASE}/properties/inquiries/",
            {"property": str(listed_property.pk), "name": "Lia", "email": "lia@v.test", "message": "Quero visitar",
             "contact_preferences": ["WHATSAPP"]},
            format="json",
        )

    assert r.status_code == 201, r.content
    assert len(sent) == 1
    assert sent[0]["to_email"] == "imob@x.test"
    assert sent[0]["cc"] == ["contato@petropolis.test"]
    assert sent[0]["subject"].startswith("[Cód - AB12] - Lia tem interesse no imóvel")
    assert sent[0]["context"]["button_url"] == "https://petropolis.test/imovel/casa-ab12"
    request = urlopen.call_args[0][0]
    assert request.full_url == f"http://imob-rest.vistahost.com.br/lead?key={'k' * 32}"
    inquiry = PropertyInquiry.objects.get()
    assert inquiry.forwarded_to_crm_at is not None
    assert IntegrationLog.objects.get().succeeded is True


def test_ip_do_visitante_so_com_o_segredo(api_client, listed_property, settings):
    settings.SITE_PROXY_SECRET = "s3gr3do"
    payload = {"property": str(listed_property.pk), "name": "Lia", "email": "lia@v.test", "message": "oi"}

    api_client.post(f"{BASE}/properties/inquiries/", payload, format="json", HTTP_X_VISITOR_IP="200.1.2.3", HTTP_X_SITE_PROXY_SECRET="errado")
    api_client.post(f"{BASE}/properties/inquiries/", payload, format="json", HTTP_X_VISITOR_IP="200.1.2.3", HTTP_X_SITE_PROXY_SECRET="s3gr3do")

    ips = list(PropertyInquiry.objects.order_by("created_at").values_list("ip_address", flat=True))
    assert ips[0] != "200.1.2.3"
    assert ips[1] == "200.1.2.3"


def test_link_de_reset_usa_o_site_do_portal(portal, settings, mocker):
    from core.models import User
    from core.modules.user.service.user_service import UserService

    settings.URL_FORGOT_PASSWORD = "http://fallback.test/redefinir-senha"
    user = User.objects.create_user(email="ana@x.test", password="X")
    advertiser = make_advertiser(portal, "Ana")
    advertiser.user = user
    advertiser.save()
    send = mocker.patch("core.modules.user.service.user_service.send_email_forgot_password", return_value=True)

    UserService().request_password_reset("ana@x.test", "https://homolog.petropolis.test")
    assert send.call_args.kwargs["reset_page_url"] == "https://homolog.petropolis.test/redefinir-senha"

    UserService().request_password_reset("ana@x.test", "https://site-falso.test")
    assert send.call_args.kwargs["reset_page_url"] == "https://petropolis.test/redefinir-senha"
