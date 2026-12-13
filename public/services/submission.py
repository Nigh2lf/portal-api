"""Porta de entrada dos formulários públicos: antispam, reCAPTCHA e registro do que foi barrado."""

from __future__ import annotations

import logging

from rest_framework.exceptions import PermissionDenied

from core.models import Portal, RejectedSubmission
from public.services.recaptcha import RecaptchaRejected, RecaptchaVerdict, ensure_human
from public.services.sender import ensure_sender_allowed

logger = logging.getLogger(__name__)


def _record_rejection(portal, form, data, origin, reason, verdict: RecaptchaVerdict | None = None, reference_code=""):
    try:
        RejectedSubmission.objects.create(
            portal=portal,
            form=form,
            reason=reason,
            name=(data.get("name") or "")[:150],
            email=(data.get("email") or "")[:120],
            phone=(data.get("phone") or "")[:30],
            message=(data.get("message") or "")[:4000],
            property_reference_code=(reference_code or "")[:45],
            ip_address=origin.get("ip_address"),
            referer=origin.get("referer", ""),
            is_mobile=origin.get("is_mobile", False),
            recaptcha_score=verdict.score if verdict else None,
            recaptcha_action=(verdict.action if verdict else "")[:60],
            detail=(verdict.detail if verdict else "")[:255],
        )
    except Exception:  # noqa: BLE001 - o registro da tentativa nunca troca a resposta ao visitante
        logger.exception("submission: falha ao registrar tentativa barrada (%s)", form)


def guard_submission(
    *, portal: Portal, form: str, data: dict, origin: dict, recaptcha_action: str, reference_code: str = ""
) -> RecaptchaVerdict:
    """
    Barra remetente bloqueado e reCAPTCHA reprovado, gravando a tentativa em ``RejectedSubmission``

    Args:
        portal: portal do formulário
        form: ``inquiry``, ``contact``, ``property_request`` ou ``advertiser_lead``
        data: dados validados do formulário
        origin: saída de ``request_origin`` (ip_address, referer, is_mobile)
        recaptcha_action: ação esperada do reCAPTCHA
        reference_code: código do imóvel, no "Fale com o anunciante"

    Returns:
        RecaptchaVerdict do envio aceito
    """
    try:
        ensure_sender_allowed(data["email"], origin.get("ip_address"))
    except PermissionDenied:
        _record_rejection(portal, form, data, origin, RejectedSubmission.Reason.BLOCKED_SENDER, reference_code=reference_code)
        raise
    try:
        return ensure_human(data.get("recaptcha_token"), origin.get("ip_address"), recaptcha_action)
    except RecaptchaRejected as exc:
        reason = RejectedSubmission.Reason.RECAPTCHA_MISSING if exc.missing else RejectedSubmission.Reason.RECAPTCHA_FAILED
        _record_rejection(portal, form, data, origin, reason, exc.verdict, reference_code)
        raise
