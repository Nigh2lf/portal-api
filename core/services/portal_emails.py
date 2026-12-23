"""E-mails dos portais: leads, cadastro, troca de senha e relatórios.

Cada função monta destinatários e conteúdo seguindo o legado (``Contato.php``,
``ImovelEncomenda*.php``, ``Contactar.php``, ``Cadastro.php``,
``EstatisticaDispararRelatorio.php`` e o relatório da carga do XML) e chama
``send_template_email``. Nenhuma levanta: devolvem quantos e-mails o provedor aceitou.

Os services chamam estas funções por ``dispatch_after_commit`` para o visitante não
esperar o provedor. Cada e-mail vira uma linha em ``Dispatch`` (``core/services/dispatch_log.py``):
``run`` diz se a chamada só registra os pendentes, entrega ou reenvia uma linha.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import quote

from django.conf import settings
from django.utils import timezone

from core.models import NO_MAIN_CITY_REGION, Advertiser, Dispatch, Portal, PropertyPhoto
from core.services import dispatch_log
from core.services.dispatch_log import DispatchRun
from core.services.phones import format_phone, is_valid_phone, normalize_phone
from core.services.portal_urls import absolute_media_url, portal_site_url
from core.services.services_emails import send_template_email

logger = logging.getLogger(__name__)

PURPOSE_LABELS = {"SALE": "Comprar", "RENT": "Alugar", "SEASONAL": "Temporada"}
CONTACT_PREFERENCE_LABELS = {"WHATSAPP": "WhatsApp", "PHONE": "Telefone", "EMAIL": "E-mail"}
# Mesma cor que o site usa quando o portal não tem cor cadastrada (``portal-web``: ``mappers.ts``).
DEFAULT_PRIMARY_COLOR = "#204860"
# Destaque do e-mail de interesse no imóvel (sempre claro): verde-azulado no lugar do azul-marinho.
INQUIRY_ACCENT_COLOR = "#0e7490"
AUTOMATIC_NOTE = "Este e-mail é enviado automaticamente, por favor não responda."


# ---------------------------------------------------------------------------
# Marca e remetente por portal
# ---------------------------------------------------------------------------
def portal_email_context(portal: Portal | None, **extra) -> dict:
    """Contexto de marca do portal para os templates (nome, logo, cor e e-mail de atendimento)."""
    if portal is None:
        return dict(extra)
    ctx = {
        "brand_name": portal.name,
        "support_address": portal.email,
        "site_url": portal_site_url(portal),
        "primary_color": portal.primary_color or DEFAULT_PRIMARY_COLOR,
    }
    logo = absolute_media_url(portal.logo)
    if logo:
        ctx["logo_url"] = logo
    ctx.update(extra)
    return ctx


def clean_domain(value: str) -> str:
    """Só o domínio: sem protocolo, ``www.``, usuário, porta, caminho, query ou ponto final."""
    domain = (value or "").strip().lower()
    domain = re.sub(r"^[a-z][a-z0-9+.-]*://", "", domain)
    domain = re.split(r"[/?#]", domain, maxsplit=1)[0]
    domain = domain.rsplit("@", 1)[-1].split(":", 1)[0].strip(".")
    return domain.removeprefix("www.")


def portal_sender_address(portal: Portal | None) -> str:
    """Remetente no domínio principal do portal: ``no-reply@<domínio>``; vazio se o domínio for inválido."""
    domain = clean_domain(portal.domain if portal else "")
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", domain):
        return ""
    return f"no-reply@{domain}"


def portal_sender(portal: Portal | None) -> dict:
    """Remetente com o nome do portal e o endereço no domínio do site (``portal_sender_address``)."""
    if portal is None:
        return {}
    sender = {"sender_name": portal.name}
    address = portal_sender_address(portal)
    if address:
        sender["sender_email"] = address
    return sender


def _send(
    portal,
    *,
    kind,
    to_email,
    to_name="",
    subject,
    template="notification.html",
    context=None,
    run: DispatchRun | None = None,
    source=None,
    advertiser=None,
    **kwargs,
) -> int:
    """Registra o envio em ``Dispatch`` e manda o e-mail; em modo REGISTER só deixa a linha pendente."""
    dispatch, deliver = dispatch_log.claim_dispatch(
        run,
        channel=Dispatch.Channel.EMAIL,
        kind=kind,
        recipient=to_email or "",
        recipient_name=to_name or "",
        subject=subject,
        cc=kwargs.get("cc"),
        reply_to=kwargs.get("reply_to", ""),
        portal=portal,
        advertiser=advertiser,
        source=source,
    )
    if not deliver:
        return 0
    result = send_template_email(
        to_email=to_email,
        to_name=to_name,
        subject=subject,
        template=template,
        context=portal_email_context(portal, **(context or {})),
        track=False,
        **portal_sender(portal),
        **kwargs,
    )
    dispatch_log.finish_email_dispatch(dispatch, result)
    return int(bool(result))


def _money(value) -> str:
    if value is None:
        return ""
    integer, _, cents = f"{value:,.2f}".partition(".")
    return f"R$ {integer.replace(',', '.')},{cents}"


def _row(label, value):
    return {"label": label, "value": value} if value not in (None, "") else None


def _rows(*rows):
    return [r for r in rows if r]


def _region(portal: Portal) -> str:
    """Texto da região do portal no e-mail de boas-vindas (legado: ``G_NomeCidadeEstado``)."""
    combined = list(portal.combined_portals.select_related("main_city"))
    if combined:
        names = [p.main_city.name for p in combined if p.main_city_id]
        if len(names) > 1:
            return f"{', '.join(names[:-1])} e {names[-1]}"
    city = portal.main_city
    return f"{city.name}/{city.state.code}" if city else NO_MAIN_CITY_REGION


# ---------------------------------------------------------------------------
# Leads do site
# ---------------------------------------------------------------------------
def send_contact_message_email(message_id, run: DispatchRun | None = None) -> int:
    """"Fale conosco": e-mail ao portal, com resposta direto ao visitante (legado: ``Contato.php``)."""
    from core.models import ContactMessage

    message = ContactMessage.objects.select_related("portal").filter(pk=message_id).first()
    if message is None:
        return 0
    portal = message.portal
    subject = f"[Contato Site] - {message.subject}" if message.subject else f"[Contato Site] - {message.name}"
    return _send(
        portal,
        kind=dispatch_log.KIND_CONTACT,
        run=run,
        source=message,
        to_email=portal.email,
        to_name=portal.name,
        subject=subject,
        reply_to=message.email,
        tags=["contact"],
        context={
            "heading": "Nova mensagem pelo site",
            "rows": _rows(
                _row("Nome", message.name),
                _row("E-mail", message.email),
                _row("Telefone", format_phone(message.phone)),
                _row("Assunto", message.subject),
            ),
            "message": message.message,
            "note": "Responda este e-mail para falar direto com o visitante.",
            "footer_note": f"Mensagem enviada pelo formulário de contato do {portal.name}.",
        },
    )


def _property_request_rows(request):
    bracket = " a ".join(v for v in (_money(request.min_price), _money(request.max_price)) if v)
    condo = {True: "Dentro de condomínio", False: "Fora de condomínio"}.get(request.is_in_condominium, "")
    return _rows(
        _row("Nome", request.name),
        _row("E-mail", request.email),
        _row("Telefone", format_phone(request.phone)),
        _row("Objetivo", PURPOSE_LABELS.get(request.purpose, request.purpose)),
        _row("Tipo", request.property_type.name if request.property_type_id else ""),
        _row("Cidade", request.city.name if request.city_id else ""),
        _row("Bairro", request.neighborhood.name if request.neighborhood_id else ""),
        _row("Faixa de valor", bracket),
        _row("Condomínio", condo),
        _row("Recurso", request.get_funding_display() if request.funding else ""),
    )


def _load_property_request(request_id):
    from core.models import PropertyRequest

    return (
        PropertyRequest.objects.select_related("portal", "property_type", "city", "neighborhood")
        .filter(pk=request_id)
        .first()
    )


def _property_request_subject(request) -> str:
    return f"[Encomenda de imóveis] - {request.portal.name}"


def send_property_request_emails(request_id, run: DispatchRun | None = None) -> int:
    """
    Encomenda de imóvel do site: aviso ao portal (legado: ``ImovelEncomenda.php``)

    Os parceiros não recebem na hora: o admin escolhe quem recebe e dispara com
    ``send_property_request_to_partners`` (legado: ``ImovelEncomenda2.php``).

    Returns:
        quantidade de e-mails aceitos pelo provedor
    """
    request = _load_property_request(request_id)
    if request is None:
        return 0
    portal = request.portal
    return _send(
        portal,
        kind=dispatch_log.KIND_PROPERTY_REQUEST,
        run=run,
        source=request,
        to_email=portal.email,
        to_name=portal.name,
        subject=_property_request_subject(request),
        reply_to=request.email,
        tags=["property_request"],
        context={
            "heading": "Nova encomenda de imóvel",
            "rows": _property_request_rows(request),
            "message": request.message,
            "message_label": "Observações",
            "note": "Para repassar aos anunciantes parceiros, abra a encomenda no admin e escolha quem recebe.",
            "footer_note": f"Encomenda enviada pelo site do {portal.name}.",
        },
    )


def send_property_request_to_partners(
    request_id, run: DispatchRun | None = None, advertiser_ids=None
) -> int:
    """
    Repassa a encomenda aos anunciantes parceiros escolhidos no admin

    Só recebe quem ainda está apto (``property_requests.partner_candidates``). No reenvio
    pelo admin (``run.only``) o destinatário é o anunciante daquela linha.

    Args:
        request_id: id da encomenda
        run: modo da execução (registrar pendentes, entregar ou reenviar uma linha)
        advertiser_ids: anunciantes escolhidos (ignorado no reenvio)

    Returns:
        quantidade de e-mails aceitos pelo provedor
    """
    from core.services.property_requests import partner_candidates

    if run is not None and run.only is not None:
        advertiser_ids = [run.only.advertiser_id] if run.only.advertiser_id else []
    if not advertiser_ids:
        return 0
    request = _load_property_request(request_id)
    if request is None:
        return 0
    portal = request.portal
    rows = _property_request_rows(request)
    subject = _property_request_subject(request)
    partners = partner_candidates().filter(pk__in=advertiser_ids).select_related("portal").order_by("name")
    sent = 0
    for advertiser in partners:
        sent += _send(
            portal,
            kind=dispatch_log.KIND_PROPERTY_REQUEST_PARTNER,
            run=run,
            source=request,
            advertiser=advertiser,
            to_email=advertiser.email,
            to_name=advertiser.name,
            subject=subject,
            reply_to=request.email,
            tags=["property_request", "partner"],
            context={
                "heading": "Um cliente está procurando imóvel",
                "intro": f"{request.name} pediu ao {portal.name} um imóvel com o perfil abaixo. "
                "Se você tiver algo assim, responda este e-mail para falar direto com o cliente.",
                "rows": rows,
                "message": request.message,
                "message_label": "Observações",
                "footer_note": f"Você recebe encomendas de imóveis porque seu plano no {advertiser.portal.name} "
                "inclui esse recurso.",
            },
        )
    return sent


def send_advertiser_lead_email(lead_id, run: DispatchRun | None = None) -> int:
    """"Quero anunciar" (landing B2B): e-mail comercial ao portal (legado: ``landing2/index.php``)."""
    from core.models import AdvertiserLead

    lead = AdvertiserLead.objects.select_related("portal").filter(pk=lead_id).first()
    if lead is None:
        return 0
    portal = lead.portal
    return _send(
        portal,
        kind=dispatch_log.KIND_ADVERTISER_LEAD,
        run=run,
        source=lead,
        to_email=portal.email,
        to_name=portal.name,
        subject=f"[Quero anunciar] {lead.name}" + (f" - {lead.company}" if lead.company else ""),
        reply_to=lead.email,
        tags=["advertiser_lead"],
        context={
            "heading": "Novo interessado em anunciar",
            "rows": _rows(
                _row("Nome", lead.name),
                _row("E-mail", lead.email),
                _row("Telefone", format_phone(lead.phone)),
                _row("Imobiliária", lead.company),
            ),
            "message": lead.message,
            "footer_note": f"Contato enviado pela página Anunciar do {portal.name}.",
        },
    )


def _cover_url(property_obj) -> str:
    photo = (
        PropertyPhoto.objects.filter(property=property_obj)
        .order_by("-is_cover", "sort_order")
        .only("image", "thumbnail", "source_url")
        .first()
    )
    if photo is None:
        return ""
    return absolute_media_url(photo.thumbnail) or absolute_media_url(photo.image) or photo.source_url


def _count(value, singular: str, plural: str) -> str:
    return f"{value} {singular if value == 1 else plural}" if value else ""


def _property_card(prop) -> dict:
    """Resumo do imóvel para o cartão do e-mail: foto, preços e características."""
    prices = (
        ("venda", prop.sale_price),
        ("por mês", prop.rent_price),
        ("temporada", prop.seasonal_rent_price),
    )
    area = prop.built_area or prop.total_area
    specs = (
        _count(prop.bedrooms, "quarto", "quartos"),
        _count(prop.bathrooms, "banheiro", "banheiros"),
        _count(prop.parking_spaces, "vaga", "vagas"),
        f"{area:.0f} m²" if area else "",
    )
    return {
        "title": prop.title,
        "image_url": _cover_url(prop),
        "prices": [{"label": label, "value": _money(value)} for label, value in prices if value],
        "specs": ", ".join(s for s in specs if s),
    }


def send_property_inquiry_email(inquiry_id, run: DispatchRun | None = None) -> int:
    """
    "Fale com o anunciante": e-mail ao anunciante com cópia ao portal e resposta ao visitante
    (legado: ``Contactar.php``)
    """
    from core.models import PropertyInquiry

    inquiry = (
        PropertyInquiry.objects.select_related("portal", "advertiser", "property", "property__property_type", "property__neighborhood")
        .filter(pk=inquiry_id)
        .first()
    )
    if inquiry is None:
        return 0
    portal = inquiry.portal
    advertiser = inquiry.advertiser
    prop = inquiry.property
    code = inquiry.property_reference_code or (prop.reference_code if prop else "")
    site = portal_site_url(portal)
    phone = normalize_phone(inquiry.phone)
    phone = phone if is_valid_phone(phone) else ""
    reply_subject = quote(f"Seu interesse no imóvel {code} - {portal.name}")
    greeting = quote(f"Olá, {inquiry.name}! Recebi seu contato sobre o imóvel {code} pelo {portal.name}.")
    preferences = ", ".join(CONTACT_PREFERENCE_LABELS.get(p, p) for p in inquiry.contact_preferences or [])
    # Anunciante sem e-mail real (importado com o endereço provisório): o portal recebe e repassa.
    has_email = advertiser.email and not advertiser.email.endswith("@sem-email.local")
    to_email = advertiser.email if has_email else portal.email
    return _send(
        portal,
        kind=dispatch_log.KIND_INQUIRY,
        run=run,
        source=inquiry,
        advertiser=advertiser,
        to_email=to_email,
        to_name=advertiser.name,
        subject=f"[Cód - {code}] - {inquiry.name} tem interesse no imóvel - {portal.name}",
        reply_to=inquiry.email,
        cc=[portal.email] if to_email != portal.email else [],
        tags=["inquiry"],
        template="property_inquiry.html",
        context={
            "primary_color": INQUIRY_ACCENT_COLOR,
            "preheader": f"Imóvel {code}: {inquiry.message}"[:140],
            "lead_name": inquiry.name,
            "lead_email": inquiry.email,
            "lead_phone": format_phone(inquiry.phone),
            "phone_url": f"tel:+55{phone}" if phone else "",
            "preferences": preferences,
            "message": inquiry.message,
            "code": code,
            "property": _property_card(prop) if prop else None,
            "property_url": f"{site}/imovel/{prop.slug}" if prop else "",
            "email_url": f"mailto:{quote(inquiry.email, safe='@')}?subject={reply_subject}",
            "whatsapp_url": f"https://wa.me/55{phone}?text={greeting}" if phone else "",
            "inbox_url": f"{site}/painel/ofertas",
            "footer_note": f"Você recebeu este contato por anunciar no {portal.name}.",
        },
    )


# ---------------------------------------------------------------------------
# Conta do anunciante
# ---------------------------------------------------------------------------
def send_advertiser_welcome_emails(advertiser_id, run: DispatchRun | None = None) -> int:
    """Cadastro pelo site: boas-vindas ao anunciante e aviso ao portal (legado: ``Cadastro.php``)."""
    advertiser = (
        Advertiser.objects.select_related("portal", "portal__main_city__state", "plan").filter(pk=advertiser_id).first()
    )
    if advertiser is None:
        return 0
    portal = advertiser.portal
    site = portal_site_url(portal)
    sent = _send(
        portal,
        kind=dispatch_log.KIND_WELCOME,
        run=run,
        source=advertiser,
        advertiser=advertiser,
        to_email=advertiser.email,
        to_name=advertiser.name,
        subject=f"Bem-vindo(a) ao {portal.name}",
        template="advertiser_welcome.html",
        reply_to=portal.email,
        tags=["welcome"],
        context={
            "name": advertiser.name,
            "region": _region(portal),
            "plan_name": advertiser.plan.name,
            "pending_activation": not advertiser.is_published,
            "panel_url": f"{site}/painel",
        },
    )
    sent += _send(
        portal,
        kind=dispatch_log.KIND_NEW_ADVERTISER,
        run=run,
        source=advertiser,
        advertiser=advertiser,
        to_email=portal.signup_notification_email or portal.email,
        to_name=portal.name,
        subject=f"Novo Cadastro no site {portal.name}",
        reply_to=advertiser.email,
        tags=["new_advertiser"],
        context={
            "heading": "Novo anunciante cadastrado",
            "rows": _rows(
                _row("Nome", advertiser.name),
                _row("Tipo", advertiser.get_type_display()),
                _row("E-mail", advertiser.email),
                _row("Telefone", format_phone(advertiser.phone)),
                _row("Plano", advertiser.plan.name),
                _row("Cupom de desconto", advertiser.coupon),
                _row("Situação", "Publicado" if advertiser.is_published else "Aguardando ativação do plano"),
            ),
            "footer_note": f"Cadastro feito pelo site do {portal.name}.",
        },
    )
    return sent


def send_password_changed_email(user_id, run: DispatchRun | None = None) -> int:
    """Aviso ao anunciante de que a senha foi trocada pelo painel."""
    from core.models import User

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return 0
    advertiser = Advertiser.objects.select_related("portal").filter(user=user).first()
    portal = advertiser.portal if advertiser else None
    return _send(
        portal,
        kind=dispatch_log.KIND_PASSWORD_CHANGED,
        run=run,
        source=user,
        advertiser=advertiser,
        to_email=user.email,
        to_name=user.name or "",
        subject="Sua senha foi alterada",
        tags=["password_changed"],
        context={
            "heading": "Sua senha foi alterada",
            "intro": "A senha da sua conta acabou de ser trocada pelo painel do anunciante.",
            "note": "Se não foi você, use \"Esqueci minha senha\" na página de login para criar uma nova "
            f"e avise a equipe pelo e-mail {portal.email if portal else ''}.".strip(),
        },
    )


# ---------------------------------------------------------------------------
# Relatórios
# ---------------------------------------------------------------------------
def monthly_report_message(advertiser, totals: dict, period_label: str, heading: str = "Relatório mensal") -> dict:
    """
    Assunto, destinatário e contexto do relatório de estatísticas do anunciante

    Usado pelo envio e pela pré-visualização do admin, para os dois mostrarem o mesmo e-mail.

    Args:
        advertiser: anunciante (com ``portal`` carregado)
        totals: saída de ``AdvertiserStatsService.period``
        period_label: ex.: "Novembro/2026" ou "01/12/2026 a 22/12/2026"
        heading: título do e-mail e do assunto ("Relatório mensal" ou "Relatório do período")

    Returns:
        dict com ``to_email``, ``to_name``, ``subject``, ``template`` e ``context``
    """
    portal = advertiser.portal

    def fmt(n):
        return f"{n:,}".replace(",", ".")

    rows = [
        {"label": "Total de imóveis", "value": fmt(totals["properties"])},
        {"label": "Visualizações dos anúncios", "value": fmt(totals["views"])},
        {"label": "Mensagens", "value": fmt(totals["inquiries"])},
        {"label": "Telefonemas", "value": fmt(totals["phone_clicks"])},
        {"label": "WhatsApp", "value": fmt(totals["whatsapp_clicks"])},
    ]
    if advertiser.receives_property_requests:
        rows.append({"label": "Encomendas", "value": fmt(totals["property_requests"])})
    return {
        "to_email": advertiser.email,
        "to_name": advertiser.name,
        # Mês fechado mantém o assunto do legado ("Relatório Mensal").
        "subject": f"{portal.name} - {'Relatório Mensal' if heading == 'Relatório mensal' else heading} {advertiser.name}",
        "template": "monthly_report.html",
        "context": {
            "heading": heading,
            "advertiser_name": advertiser.name,
            "period_label": period_label,
            "rows": rows,
            "total_leads": fmt(totals["total_leads"]),
            "panel_url": f"{portal_site_url(portal)}/painel/estatisticas",
            "footer_note": AUTOMATIC_NOTE,
        },
    }


def render_report_preview(advertiser, message: dict) -> str:
    """HTML final de ``monthly_report_message``, com a marca do portal, sem enviar nada."""
    from django.template.loader import render_to_string

    return render_to_string(message["template"], portal_email_context(advertiser.portal, **message["context"]))


def send_monthly_report_email(advertiser, totals: dict, period_label: str, heading: str = "Relatório mensal") -> int:
    """
    Relatório de estatísticas ao anunciante (legado: ``EstatisticaDispararRelatorio.php``)

    Args:
        advertiser: anunciante (com ``portal`` carregado)
        totals: saída de ``AdvertiserStatsService.period``
        period_label: ex.: "Novembro/2026"
        heading: "Relatório mensal" (mês fechado) ou "Relatório do período"
    """
    message = monthly_report_message(advertiser, totals, period_label, heading)
    return _send(
        advertiser.portal,
        kind=dispatch_log.KIND_MONTHLY_REPORT,
        source=advertiser,
        advertiser=advertiser,
        to_email=message["to_email"],
        to_name=message["to_name"],
        subject=message["subject"],
        template=message["template"],
        reply_to=advertiser.portal.email,
        tags=["monthly_report"],
        context=message["context"],
    )


def send_import_report_email(run, problems: list[dict], problems_more: int = 0) -> int:
    """
    Relatório da carga do XML ao anunciante (legado: ``Relatorio-Carga-Diaria.html``)

    Args:
        run: ``XmlImportRun`` concluída
        problems: [{code, reason}] dos imóveis que ficaram de fora
        problems_more: quantos ficaram fora da lista (limite do e-mail)
    """
    advertiser = run.advertiser
    portal = advertiser.portal
    bcc = getattr(settings, "XML_IMPORT_REPORT_EMAIL", "")
    return _send(
        portal,
        kind=dispatch_log.KIND_IMPORT_REPORT,
        source=run,
        advertiser=advertiser,
        to_email=advertiser.email,
        to_name=advertiser.name,
        subject=f"Relatório Importação - {advertiser.name}",
        template="import_report.html",
        reply_to=portal.email,
        cc=[bcc] if bcc else None,
        tags=["import_report"],
        context={
            "advertiser_name": advertiser.name,
            "finished_at": run.finished_at or run.started_at,
            "total": run.total_properties,
            "valid": run.valid_properties,
            "invalid": run.invalid_properties,
            "problems": problems,
            "problems_more": problems_more,
            "docs_url": f"{portal_site_url(portal)}/integracao-xml",
            "footer_note": AUTOMATIC_NOTE,
        },
    )


def _datetime(value) -> str:
    return timezone.localtime(value).strftime("%d/%m/%Y %H:%M") if value else ""


def send_import_batch_started_email(batch, to_email: str, advertiser_names: list[str]) -> int:
    """
    Aviso de que um lote da importação XML começou

    Args:
        batch: ``XmlImportBatch`` em execução
        to_email: destinatário (Configurações gerais)
        advertiser_names: anunciantes na fila, na ordem de execução
    """
    if not to_email:
        return 0
    portal = Portal.objects.filter(legacy_id=1).first()
    created_by = getattr(batch.created_by, "email", "") if batch.created_by_id else ""
    return _send(
        portal,
        kind=dispatch_log.KIND_IMPORT_STARTED,
        source=batch,
        to_email=to_email,
        subject=f"Importação XML iniciada ({batch.total_advertisers} anunciantes)",
        tags=["import_started"],
        context={
            "heading": f"Importação XML iniciada ({batch.get_origin_display().lower()})",
            "rows": _rows(
                _row("Origem", batch.get_origin_display()),
                _row("Escopo", batch.get_scope_display()),
                _row("Início", _datetime(batch.started_at)),
                _row("Anunciantes no lote", str(batch.total_advertisers)),
                _row("Pedido por", created_by),
                _row("Não começa anunciante depois de", _datetime(batch.deadline_at)),
            ),
            "message": "\n".join(advertiser_names),
            "message_label": "Anunciantes na fila",
            "note": "Você recebe outro e-mail com o resumo de cada anunciante quando o lote terminar.",
            "footer_note": AUTOMATIC_NOTE,
        },
    )


def send_import_batch_summary_email(batch, summary: dict, advertisers: list[dict], to_email: str) -> int:
    """
    Resumo do lote da importação XML ao terminar, com uma linha por anunciante

    Args:
        batch: ``XmlImportBatch`` encerrado
        summary: resumo de ``run_batch`` (``ja_importados_hoje``, ``para_proxima_noite``...)
        advertisers: linhas por anunciante (``xml_import.services.reports.batch_advertiser_rows``)
        to_email: destinatário (Configurações gerais)
    """
    if not to_email:
        return 0
    portal = Portal.objects.filter(legacy_id=1).first()
    return _send(
        portal,
        kind=dispatch_log.KIND_IMPORT_BATCH,
        source=batch,
        to_email=to_email,
        subject=f"Importação XML: {batch.get_status_display()} ({batch.ok} ok, {batch.failed} com falha)",
        template="import_batch_summary.html",
        tags=["import_batch"],
        context={
            "heading": f"Importação XML {batch.get_origin_display().lower()}: {batch.get_status_display()}",
            "rows": _rows(
                _row("Início", _datetime(batch.started_at)),
                _row("Fim", _datetime(batch.finished_at)),
                _row("Anunciantes no lote", str(batch.total_advertisers)),
                _row("Importados", str(batch.ok)),
                _row("Com falha", str(batch.failed)),
                _row("Já importados hoje", str(summary.get("ja_importados_hoje", 0))),
                _row("Para a próxima noite", str(summary.get("para_proxima_noite", 0))),
                _row("Cancelados", str(batch.cancelled)),
            ),
            "advertisers": advertisers,
            "footer_note": AUTOMATIC_NOTE,
        },
    )
