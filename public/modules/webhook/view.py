import secrets
from datetime import datetime, timezone

from django.conf import settings
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny

from core.classes.base_viewset import BaseViewSet
from core.classes.exception_handler import envelope_success
from core.services.dispatch_log import apply_delivery_event


def _event_time(item):
    try:
        return datetime.fromtimestamp(int(item.get("ts_event") or item.get("ts")), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


class BrevoWebhookViewSet(BaseViewSet):
    # allow-any: a Brevo chama sem login; protegido pelo segredo BREVO_WEBHOOK_SECRET na URL ou no Authorization.
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes: list = []

    def create(self, request):
        """
        Eventos de entrega dos e-mails transacionais (entregue, bounce, spam, aberto)

        Returns:
            envelope com `{updated}`: quantos disparos receberam o evento
        """
        expected = getattr(settings, "BREVO_WEBHOOK_SECRET", "")
        if not expected:
            raise NotFound("Webhook não configurado.")
        sent = request.query_params.get("token") or (request.META.get("HTTP_AUTHORIZATION") or "").removeprefix("Bearer ").strip()
        if not sent or not secrets.compare_digest(sent, expected):
            raise PermissionDenied("Token inválido.")

        items = request.data if isinstance(request.data, list) else [request.data]
        updated = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            updated += apply_delivery_event(
                message_id=str(item.get("message-id") or item.get("messageId") or ""),
                email=str(item.get("email") or ""),
                event=str(item.get("event") or ""),
                when=_event_time(item),
                detail=str(item.get("reason") or ""),
            )
        return envelope_success(data={"updated": updated})
