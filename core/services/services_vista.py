"""Encaminha o lead do "Fale com o anunciante" ao CRM Vista do anunciante.

Legado: ``RetornoLeadVista`` em ``FuncoesFormatacao.php``: ``POST {url}/lead?key={chave}``
com o campo ``cadastro`` = JSON ``{"lead": {nome, fone, email, mensagem, veiculo, anuncio}}``.
Só roda quando a integração tem a URL da API e a chave do cliente. Cada chamada fica
em ``IntegrationLog`` e em ``Dispatch`` (ligada à mensagem, visível no admin); deu certo,
``PropertyInquiry.forwarded_to_crm_at`` é preenchido.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.utils import timezone

from core.models import AdvertiserIntegration, Dispatch, IntegrationLog, PropertyInquiry
from core.services import dispatch_log
from core.services.dispatch_log import DispatchRun

logger = logging.getLogger(__name__)

SERVICE_NAME = "vista_lead"


def vista_integration(advertiser_id):
    """Integração do anunciante com URL e chave do Vista preenchidas, ou None."""
    return (
        AdvertiserIntegration.objects.filter(advertiser_id=advertiser_id)
        .exclude(vista_api_url="")
        .exclude(vista_customer_key="")
        .first()
    )


def build_vista_payload(inquiry: PropertyInquiry) -> dict:
    return {
        "lead": {
            "nome": inquiry.name,
            "fone": inquiry.phone,
            "email": inquiry.email,
            "mensagem": inquiry.message,
            "veiculo": inquiry.portal.name,
            "anuncio": inquiry.property_reference_code,
        }
    }


def forward_inquiry_to_vista(inquiry_id, run: DispatchRun | None = None) -> bool:
    """
    Envia o lead ao Vista do anunciante, quando houver integração

    Args:
        inquiry_id: PropertyInquiry
        run: modo do registro em ``Dispatch`` (pendente, entrega ou reenvio)

    Returns:
        True se o Vista aceitou; False sem integração ou em falha (nunca levanta)
    """
    inquiry = PropertyInquiry.objects.select_related("portal").filter(pk=inquiry_id).first()
    if inquiry is None:
        return False
    integration = vista_integration(inquiry.advertiser_id)
    if integration is None:
        return False

    payload = build_vista_payload(inquiry)
    base_url = integration.vista_api_url.rstrip("/")
    request_payload = json.dumps({"url": f"{base_url}/lead", **payload}, ensure_ascii=False)
    dispatch, deliver = dispatch_log.claim_dispatch(
        run,
        channel=Dispatch.Channel.CRM,
        kind=dispatch_log.KIND_VISTA_LEAD,
        recipient=f"{base_url}/lead",
        recipient_name="CRM Vista",
        subject=f"Lead do imóvel {inquiry.property_reference_code}",
        portal=inquiry.portal,
        advertiser=inquiry.advertiser,
        source=inquiry,
        request_payload=request_payload,
    )
    if not deliver:
        return False
    url = f"{integration.vista_api_url.rstrip('/')}/lead?{urllib.parse.urlencode({'key': integration.vista_customer_key})}"
    body = urllib.parse.urlencode({"cadastro": json.dumps(payload, ensure_ascii=False)}).encode("utf-8")
    req = urllib.request.Request(  # noqa: S310 - URL cadastrada pelo admin para o anunciante
        url,
        data=body,
        method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
    )
    succeeded = False
    response_text = ""
    try:
        with urllib.request.urlopen(req, timeout=settings.VISTA_TIMEOUT) as resp:  # noqa: S310
            response_text = resp.read().decode("utf-8", errors="replace")[:4000]
            succeeded = 200 <= resp.status < 300
    except urllib.error.HTTPError as exc:
        response_text = f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:2000]}"
    except Exception as exc:  # noqa: BLE001 - CRM fora do ar não derruba nada
        response_text = f"{type(exc).__name__}: {exc}"

    if succeeded:
        try:
            data = json.loads(response_text or "{}")
            # O Vista responde 200 com {"status": 4xx, "message": ...} quando recusa.
            if isinstance(data, dict) and str(data.get("status", "200"))[:1] in ("4", "5"):
                succeeded = False
        except ValueError:
            pass

    IntegrationLog.objects.create(
        advertiser_id=inquiry.advertiser_id,
        service=SERVICE_NAME,
        request_payload=request_payload,
        response_payload=response_text,
        succeeded=succeeded,
    )
    dispatch_log.finish_dispatch(dispatch, ok=succeeded, response=response_text)
    if succeeded:
        PropertyInquiry.objects.filter(pk=inquiry.pk).update(forwarded_to_crm_at=timezone.now())
    else:
        logger.warning("Vista recusou o lead %s: %s", inquiry.pk, response_text[:300])
    return succeeded
