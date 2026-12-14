"""Brevo (ex-Sendinblue) — API transacional ``POST /v3/smtp/email``.

Documentação: https://developers.brevo.com/reference/sendtransacemail
Autenticação: header ``api-key``.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import urllib.request
from urllib.error import HTTPError, URLError

from .base import EmailMessage, EmailService, SendResult

logger = logging.getLogger(__name__)


class BrevoEmailService(EmailService):
    DEFAULT_URL = "https://api.brevo.com/v3/smtp/email"

    def __init__(self, *, api_key: str, sender_name: str, sender_email: str, api_url: str = DEFAULT_URL, timeout: int = 10):
        self.api_key = api_key
        self.api_url = api_url or self.DEFAULT_URL
        self.sender_name = sender_name
        self.sender_email = sender_email
        self.timeout = timeout

    def build_payload(self, message: EmailMessage) -> dict:
        """Monta o corpo no formato da Brevo."""
        payload: dict = {
            "sender": {
                "name": message.sender_name or self.sender_name,
                "email": message.sender_email or self.sender_email,
            },
            "to": [{"email": message.to_email, **({"name": message.to_name} if message.to_name else {})}],
            "subject": message.subject,
            "htmlContent": message.html_content,
        }
        if message.text_content:
            payload["textContent"] = message.text_content
        if message.reply_to:
            payload["replyTo"] = {"email": message.reply_to}
        if message.cc:
            payload["cc"] = [{"email": e} for e in message.cc]
        if message.tags:
            payload["tags"] = message.tags
        return payload

    def send(self, message: EmailMessage) -> SendResult:
        result = self._post(message)
        if result or not self._sender_rejected(message, result):
            return result
        # Remetente do domínio do portal ainda não autenticado na Brevo: o e-mail não pode se perder.
        logger.warning(
            "Brevo recusou o remetente %s; reenviando com %s. Autentique o domínio na Brevo.",
            message.sender_email,
            self.sender_email,
        )
        fallback = self._post(dataclasses.replace(message, sender_email=""))
        if fallback:
            return dataclasses.replace(fallback, error=f"Remetente {message.sender_email} recusado; enviado com {self.sender_email}.")
        return fallback

    def _sender_rejected(self, message: EmailMessage, result: SendResult) -> bool:
        """Recusa por remetente (domínio não autenticado/remetente inválido) com remetente próprio da mensagem."""
        if not message.sender_email or message.sender_email.lower() == (self.sender_email or "").lower():
            return False
        error = result.error.lower()
        return error.startswith(("brevo http 400", "brevo http 403")) and "sender" in error

    def _post(self, message: EmailMessage) -> SendResult:
        data = json.dumps(self.build_payload(message)).encode("utf-8")
        req = urllib.request.Request(  # noqa: S310 - URL fixa da Brevo (ou settings)
            self.api_url,
            data=data,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json", "api-key": self.api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                body = resp.read().decode("utf-8", errors="replace")
                if 200 <= resp.status < 300:
                    message_id = ""
                    with contextlib.suppress(Exception):  # corpo sem JSON não invalida o envio
                        message_id = str(json.loads(body or "{}").get("messageId") or "")
                    return SendResult(True, message_id=message_id)
                logger.error("Brevo rejeitou o envio: status=%s", resp.status)
                return SendResult(False, error=f"Brevo respondeu {resp.status}: {body[:300]}")
        except HTTPError as e:
            detail = ""
            with contextlib.suppress(Exception):  # corpo opcional
                detail = e.read().decode("utf-8", errors="replace")[:300]
            logger.error("Brevo HTTPError %s: %s %s", e.code, e.reason, detail)
            return SendResult(False, error=f"Brevo HTTP {e.code} {e.reason}: {detail}".strip())
        except (URLError, TimeoutError) as e:
            logger.error("Brevo indisponível: %s", e)
            return SendResult(False, error=f"Brevo indisponível: {e}")
        except Exception as e:  # noqa: BLE001 - e-mail nunca derruba o fluxo de negócio
            logger.exception("Falha inesperada ao enviar e-mail via Brevo.")
            return SendResult(False, error=f"{type(e).__name__}: {e}")
