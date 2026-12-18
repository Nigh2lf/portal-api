"""Registro de cada envio do sistema (e-mail e CRM) em ``Dispatch``, para auditoria no admin.

Fluxo de um lead: o service chama ``dispatch_after_commit(fn, id)``. A função de envio
roda duas vezes: na hora, em modo ``REGISTER``, só grava as linhas ``PENDING`` (dentro
da transação do lead); depois do commit, em modo ``DELIVER``, envia e fecha cada linha.
Se o processo cair entre as duas, a linha fica pendente e aparece no admin.

Reenvio: a mesma função roda com ``DispatchRun(only=<linha>)`` e só o envio daquela
linha (mesmo tipo e destinatário) é refeito.

Nada aqui levanta: falha ao registrar nunca impede o envio nem o lead.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from core.models import Dispatch
from core.services.background_tasks import run_after_commit

logger = logging.getLogger(__name__)

REGISTER = "register"
DELIVER = "deliver"

SOURCE_TYPES = {
    "PropertyInquiry": "property_inquiry",
    "ContactMessage": "contact_message",
    "PropertyRequest": "property_request",
    "AdvertiserLead": "advertiser_lead",
    "Advertiser": "advertiser",
    "User": "user",
    "XmlImportRun": "xml_import_run",
    "XmlImportBatch": "xml_import_batch",
}

KIND_INQUIRY = "inquiry"
KIND_VISTA_LEAD = "vista_lead"
KIND_CONTACT = "contact"
KIND_PROPERTY_REQUEST = "property_request"
KIND_PROPERTY_REQUEST_PARTNER = "property_request_partner"
KIND_ADVERTISER_LEAD = "advertiser_lead"
KIND_WELCOME = "welcome"
KIND_NEW_ADVERTISER = "new_advertiser"
KIND_PASSWORD_CHANGED = "password_changed"  # noqa: S105 - tipo de e-mail, não senha
KIND_MONTHLY_REPORT = "monthly_report"
KIND_IMPORT_REPORT = "import_report"
KIND_IMPORT_BATCH = "import_batch"
KIND_IMPORT_STARTED = "import_started"

# Eventos do webhook da Brevo: o de maior peso prevalece; os finais (9) não são sobrescritos por entrega.
DELIVERY_EVENT_RANK = {
    "request": 1,
    "deferred": 2,
    "soft_bounce": 2,
    "delivered": 3,
    "opened": 4,
    "unique_opened": 4,
    "proxy_open": 4,
    "click": 5,
    "hard_bounce": 9,
    "invalid_email": 9,
    "blocked": 9,
    "error": 9,
    "spam": 9,
    "unsubscribed": 9,
}


@dataclass
class DispatchRun:
    """Como a função de envio deve agir: registrar pendentes, entregar ou reenviar só uma linha."""

    mode: str = DELIVER
    only: Dispatch | None = None
    matched: bool = False


def source_ref(source) -> tuple[str, object]:
    """Par ``(source_type, source_id)`` do registro de origem; ``("", None)`` sem origem."""
    if source is None:
        return "", None
    name = type(source).__name__
    return SOURCE_TYPES.get(name, name.lower()), source.pk


def claim_dispatch(
    run: DispatchRun | None,
    *,
    channel: str,
    kind: str,
    recipient: str,
    recipient_name: str = "",
    subject: str = "",
    cc: list[str] | None = None,
    reply_to: str = "",
    portal=None,
    advertiser=None,
    source=None,
    request_payload: str = "",
) -> tuple[Dispatch | None, bool]:
    """
    Linha de ``Dispatch`` deste envio e se ele deve acontecer agora

    Args:
        run: modo da execução (None = entregar)
        channel: ``Dispatch.Channel``
        kind: tipo do envio (constantes ``KIND_*``)
        recipient: e-mail ou URL do CRM
        source: registro de origem (lead, anunciante...)

    Returns:
        (dispatch, deliver): dispatch pode ser None se o registro falhou; deliver False em
        modo REGISTER ou quando o reenvio é de outra linha
    """
    run = run or DispatchRun()
    recipient = (recipient or "")[:255]
    if run.only is not None:
        if run.only.kind != kind or (run.only.recipient or "").lower() != recipient.lower():
            return None, False
        run.matched = True
        return run.only, True

    source_type, source_id = source_ref(source)
    fields = {
        "recipient_name": (recipient_name or "")[:150],
        "subject": (subject or "")[:255],
        "cc": [c for c in (cc or []) if c],
        "reply_to": (reply_to or "")[:254],
        "portal": portal,
        "advertiser": advertiser,
        "request_payload": request_payload,
    }
    try:
        dispatch = None
        # Savepoint: erro ao registrar não pode invalidar a transação de quem chamou.
        with transaction.atomic():
            dispatch = _open_dispatch(run, channel, kind, recipient, source_type, source_id, fields)
    except Exception:  # noqa: BLE001 - auditoria nunca impede o envio
        logger.exception("dispatch_log: falha ao registrar %s para %s", kind, recipient)
        dispatch = None
    return dispatch, run.mode == DELIVER


def _open_dispatch(run, channel, kind, recipient, source_type, source_id, fields) -> Dispatch:
    """Reaproveita a linha pendente gravada no modo REGISTER ou cria uma nova."""
    dispatch = None
    if run.mode == DELIVER and source_id is not None:
        dispatch = (
            Dispatch.objects.filter(
                source_type=source_type,
                source_id=source_id,
                channel=channel,
                kind=kind,
                recipient__iexact=recipient,
                status=Dispatch.Status.PENDING,
                attempts=0,
            )
            .order_by("created_at")
            .first()
        )
    if dispatch is None:
        dispatch = Dispatch.objects.create(
            channel=channel, kind=kind, recipient=recipient, source_type=source_type, source_id=source_id, **fields
        )
    return dispatch


def finish_dispatch(dispatch: Dispatch | None, *, ok: bool, message_id: str = "", response: str = "", user=None) -> None:
    """
    Fecha a linha com o resultado do envio

    Args:
        dispatch: linha aberta por ``claim_dispatch`` (None = nada a fazer)
        ok: o provedor/CRM aceitou
        message_id: id devolvido pelo provedor de e-mail
        response: resposta do provedor ou erro
        user: quem pediu o reenvio pelo admin
    """
    if dispatch is None:
        return
    try:
        dispatch.status = Dispatch.Status.SENT if ok else Dispatch.Status.FAILED
        dispatch.attempts = (dispatch.attempts or 0) + 1
        dispatch.response = (response or "")[:4000]
        dispatch.provider_message_id = (message_id or "")[:255]
        dispatch.delivery_event = ""
        dispatch.delivery_event_at = None
        dispatch.delivery_detail = ""
        if ok:
            dispatch.sent_at = timezone.now()
        if user is not None and getattr(user, "is_authenticated", False):
            dispatch.updated_by = user
        dispatch.save()
    except Exception:  # noqa: BLE001 - auditoria nunca impede o envio
        logger.exception("dispatch_log: falha ao fechar o disparo %s", dispatch.pk)


def finish_email_dispatch(dispatch: Dispatch | None, result, user=None) -> None:
    """Fecha a linha a partir do retorno do serviço de e-mail (``SendResult`` ou booleano)."""
    finish_dispatch(
        dispatch,
        ok=bool(result),
        message_id=getattr(result, "message_id", "") or "",
        response=getattr(result, "error", "") or "",
        user=user,
    )


def dispatch_after_commit(fn, obj_id) -> None:
    """
    Registra os envios de ``fn`` como pendentes agora e agenda a entrega para depois do commit

    Args:
        fn: função de envio com a assinatura ``fn(obj_id, run=None)``
        obj_id: id do registro de origem
    """
    try:
        with transaction.atomic():
            fn(obj_id, run=DispatchRun(mode=REGISTER))
    except Exception:  # noqa: BLE001 - sem o pendente, o envio ainda acontece e é registrado na entrega
        logger.exception("dispatch_log: falha ao registrar pendentes de %s", getattr(fn, "__name__", fn))
    run_after_commit(fn, obj_id)


def apply_delivery_event(message_id: str, email: str, event: str, when: datetime | None = None, detail: str = "") -> bool:
    """
    Grava no disparo o evento de entrega recebido do provedor

    Args:
        message_id: id da mensagem no provedor
        email: destinatário do evento (eventos de cópias são ignorados)
        event: nome do evento (``delivered``, ``hard_bounce``...)
        when: data do evento
        detail: motivo informado pelo provedor

    Returns:
        True se algum disparo foi atualizado
    """
    event = (event or "").strip().lower()
    if not message_id or not event:
        return False
    dispatch = Dispatch.objects.filter(provider_message_id=message_id).order_by("-created_at").first()
    if dispatch is None:
        return False
    if email and dispatch.recipient and email.lower() != dispatch.recipient.lower():
        return False
    if DELIVERY_EVENT_RANK.get(event, 0) < DELIVERY_EVENT_RANK.get(dispatch.delivery_event, 0):
        return False
    Dispatch.objects.filter(pk=dispatch.pk).update(
        delivery_event=event[:30],
        delivery_event_at=when or timezone.now(),
        delivery_detail=(detail or "")[:255],
        updated_at=timezone.now(),
    )
    return True
