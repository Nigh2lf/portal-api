from rest_framework import serializers

from core.models import Dispatch
from core.services import dispatch_log, portal_emails
from core.services.dispatch_log import DispatchRun
from core.services.services_vista import forward_inquiry_to_vista

RESENDERS = {
    dispatch_log.KIND_INQUIRY: portal_emails.send_property_inquiry_email,
    dispatch_log.KIND_VISTA_LEAD: forward_inquiry_to_vista,
    dispatch_log.KIND_CONTACT: portal_emails.send_contact_message_email,
    dispatch_log.KIND_PROPERTY_REQUEST: portal_emails.send_property_request_emails,
    dispatch_log.KIND_PROPERTY_REQUEST_PARTNER: portal_emails.send_property_request_to_partners,
    dispatch_log.KIND_ADVERTISER_LEAD: portal_emails.send_advertiser_lead_email,
    dispatch_log.KIND_WELCOME: portal_emails.send_advertiser_welcome_emails,
    dispatch_log.KIND_NEW_ADVERTISER: portal_emails.send_advertiser_welcome_emails,
}


def can_resend(dispatch: Dispatch) -> bool:
    """Só envios ligados a um lead ou cadastro podem ser refeitos a partir do registro de origem."""
    return dispatch.kind in RESENDERS and dispatch.source_id is not None


def resend_dispatch(dispatch: Dispatch, user) -> Dispatch:
    """
    Refaz o envio de uma linha, montando o conteúdo de novo a partir do registro de origem

    Args:
        dispatch: linha a reenviar
        user: usuário do admin que pediu o reenvio

    Returns:
        Dispatch atualizado (status, tentativas e resposta do provedor)
    """
    if not can_resend(dispatch):
        raise serializers.ValidationError({"detail": ["Este tipo de envio não pode ser refeito pelo painel."]})
    run = DispatchRun(only=dispatch)
    RESENDERS[dispatch.kind](dispatch.source_id, run=run)
    if not run.matched:
        raise serializers.ValidationError(
            {"detail": ["O registro de origem não existe mais ou este destinatário saiu do envio."]}
        )
    Dispatch.objects.filter(pk=dispatch.pk).update(updated_by=user)
    dispatch.refresh_from_db()
    return dispatch
