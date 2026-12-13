"""IP real do visitante quando a chamada vem do servidor do site (Next.js).

O portal-web chama a API pelo servidor (server actions e páginas), então a API
veria sempre o IP do próprio site: o throttle por IP (login, esqueci minha senha,
formulários) valeria para todos os visitantes juntos, o ``BlockedSender`` por IP
bloquearia o site inteiro e o reCAPTCHA receberia o IP errado.

O site manda o IP do visitante em ``X-Visitor-Ip`` junto com o segredo
``X-Site-Proxy-Secret`` (``SITE_PROXY_SECRET``). Só com o segredo certo o IP é
aceito; sem ele (ou sem a variável configurada) nada muda. Precisa vir antes de
qualquer middleware que leia o IP.

Com o mesmo segredo vêm a página de origem (``X-Visitor-Referer``) e o navegador
(``X-Visitor-User-Agent``) do visitante, gravados nos leads; sem eles a API veria os
do servidor do site.
"""

from __future__ import annotations

import ipaddress
import secrets

from django.conf import settings

SECRET_HEADER = "HTTP_X_SITE_PROXY_SECRET"  # noqa: S105 - nome do cabeçalho, não o segredo
VISITOR_HEADER = "HTTP_X_VISITOR_IP"
REFERER_HEADER = "HTTP_X_VISITOR_REFERER"
USER_AGENT_HEADER = "HTTP_X_VISITOR_USER_AGENT"


def _valid_ip(value: str) -> str | None:
    value = (value or "").strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


class VisitorIpMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        secret = getattr(settings, "SITE_PROXY_SECRET", "")
        sent = request.META.pop(SECRET_HEADER, "")
        visitor = request.META.pop(VISITOR_HEADER, "")
        referer = request.META.pop(REFERER_HEADER, "")
        user_agent = request.META.pop(USER_AGENT_HEADER, "")
        if secret and sent and secrets.compare_digest(sent, secret):
            if referer:
                request.META["HTTP_REFERER"] = referer[:2000]
            if user_agent:
                request.META["HTTP_USER_AGENT"] = user_agent[:500]
            ip = _valid_ip(visitor)
            if ip:
                # DRF (get_ident), client_ip() e o RequestLogger leem daqui.
                request.META["REMOTE_ADDR"] = ip
                request.META["HTTP_X_FORWARDED_FOR"] = ip
        return self.get_response(request)
