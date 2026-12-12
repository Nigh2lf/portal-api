from rest_framework.exceptions import ValidationError

from core.models import Portal, PropertyInquiry
from core.services.background_tasks import run_after_commit
from core.services.portal_emails import send_property_inquiry_email
from core.services.services_vista import forward_inquiry_to_vista
from public.services.recaptcha import ensure_human
from public.services.scope import visible_properties
from public.services.sender import ensure_sender_allowed

RECAPTCHA_ACTION = "contatar"


class InquiryService:
    def __init__(self, portal: Portal, ip: str | None):
        self.portal = portal
        self.ip = ip

    def create(self, data, *, referer="", is_mobile=False):
        """
        Grava a mensagem do visitante ao anunciante e agenda o e-mail e o CRM Vista
        (legado: ``Contactar.php``)

        Args:
            data: dados validados pelo PublicInquirySerializer
            referer: página de origem
            is_mobile: visitante em celular

        Returns:
            PropertyInquiry
        """
        prop = visible_properties(self.portal).select_related("advertiser").filter(pk=data["property"]).first()
        if prop is None:
            raise ValidationError({"property": ["Imóvel não encontrado."]})
        ensure_sender_allowed(data["email"], self.ip)
        ensure_human(data.get("recaptcha_token"), self.ip, RECAPTCHA_ACTION)
        inquiry = PropertyInquiry.objects.create(
            advertiser=prop.advertiser,
            property=prop,
            property_reference_code=prop.reference_code,
            portal=self.portal,
            name=data["name"],
            email=data["email"],
            phone=data.get("phone", ""),
            message=data["message"],
            contact_preferences=data.get("contact_preferences", []),
            ip_address=self.ip,
            referer=(referer or "")[:2000],
            is_mobile=is_mobile,
        )
        run_after_commit(send_property_inquiry_email, inquiry.pk)
        run_after_commit(forward_inquiry_to_vista, inquiry.pk)
        return inquiry
