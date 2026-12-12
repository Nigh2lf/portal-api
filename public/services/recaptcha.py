"""Validação do reCAPTCHA v3 nos formulários públicos (legado: ``CaptchaV3.php``).

Sem ``RECAPTCHA_SECRET_KEY`` a validação é desligada (dev). Com a chave, todo
envio precisa de um token aprovado: ``success`` e score >= ``RECAPTCHA_MIN_SCORE``
(0,5 como no legado). Se o Google não responder, o envio passa e o caso fica no
log: perder um lead por falha do Google é pior que deixar passar um spam.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings
from rest_framework import serializers

logger = logging.getLogger(__name__)

VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"
FAILED_MESSAGE = "Não conseguimos confirmar que o envio foi feito por uma pessoa. Recarregue a página e tente de novo."


def _query_google(token: str, ip: str | None) -> dict | None:
    data = {"secret": settings.RECAPTCHA_SECRET_KEY, "response": token}
    if ip:
        data["remoteip"] = ip
    req = urllib.request.Request(  # noqa: S310 - URL fixa do Google
        VERIFY_URL,
        data=urllib.parse.urlencode(data).encode(),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=settings.RECAPTCHA_TIMEOUT) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - indisponibilidade do Google não barra o visitante
        logger.warning("reCAPTCHA: Google não respondeu; envio aceito sem validação.", exc_info=True)
        return None


def ensure_human(token: str | None, ip: str | None = None, action: str = "") -> None:
    """
    Levanta 400 em ``recaptcha_token`` quando o token falta ou é reprovado

    Args:
        token: token gerado pelo grecaptcha.execute no navegador
        ip: IP do visitante (opcional, ajuda o Google)
        action: ação esperada (ex.: "contato"); conferida só quando informada
    """
    if not getattr(settings, "RECAPTCHA_SECRET_KEY", ""):
        return
    if not token:
        raise serializers.ValidationError({"recaptcha_token": [FAILED_MESSAGE]})
    result = _query_google(token, ip)
    if result is None:
        return
    score = float(result.get("score") or 0)
    approved = bool(result.get("success")) and score >= settings.RECAPTCHA_MIN_SCORE
    if approved and action and result.get("action") and result.get("action") != action:
        approved = False
    if not approved:
        logger.info(
            "reCAPTCHA reprovado: score=%s action=%s erros=%s ip=%s",
            result.get("score"),
            result.get("action"),
            result.get("error-codes"),
            ip,
        )
        raise serializers.ValidationError({"recaptcha_token": [FAILED_MESSAGE]})
