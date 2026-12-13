from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class EmailMessage:
    to_email: str
    subject: str
    html_content: str
    to_name: str = ""
    text_content: str = ""
    reply_to: str = ""
    cc: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    # Remetente desta mensagem; vazio = o padrão do serviço (EMAIL_SENDER_*).
    sender_name: str = ""
    sender_email: str = ""


@dataclass
class SendResult:
    """Resultado de um envio; vale como booleano (``if result``)."""

    ok: bool
    message_id: str = ""
    error: str = ""

    def __bool__(self) -> bool:
        return self.ok


class EmailService(ABC):
    """Contrato de envio: implementações nunca levantam; devolvem o resultado e logam."""

    @abstractmethod
    def send(self, message: EmailMessage) -> SendResult:
        """
        Envia a mensagem

        Args:
            message: destinatário, assunto e conteúdo

        Returns:
            SendResult: aceito ou não pelo provedor, com o id da mensagem ou o erro
        """

    def send_html(
        self,
        *,
        to_email: str,
        subject: str,
        html_content: str,
        to_name: str = "",
        reply_to: str = "",
        tags: list[str] | None = None,
        cc: list[str] | None = None,
        sender_name: str = "",
        sender_email: str = "",
    ) -> SendResult:
        return self.send(
            EmailMessage(
                to_email=to_email,
                to_name=to_name,
                subject=subject,
                html_content=html_content,
                reply_to=reply_to,
                tags=tags or [],
                cc=[c for c in (cc or []) if c and c.lower() != to_email.lower()],
                sender_name=sender_name,
                sender_email=sender_email,
            )
        )


class NullEmailService(EmailService):
    """Usado sem chave configurada (dev/testes): não envia, só registra no log."""

    def send(self, message: EmailMessage) -> SendResult:
        logger.warning("E-mail não enviado (provedor não configurado): para=%s assunto=%s", message.to_email, message.subject)
        return SendResult(False, error="Provedor de e-mail não configurado (BREVO_API_KEY vazia).")
