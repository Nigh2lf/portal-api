"""Encomendas de imóvel repassadas aos parceiros pelo admin: quem pode receber e quem recebeu.

A encomenda do site chega só ao portal. No admin, quem atende escolhe os anunciantes
parceiros e dispara; cada e-mail vira uma linha de ``Dispatch`` (tipo
``property_request_partner``, origem = a encomenda, anunciante = o parceiro). Essas linhas
são o registro de quem recebeu: o painel do anunciante e as estatísticas contam só a
encomenda que de fato chegou a ele.
"""

from __future__ import annotations

from django.db.models import Count, Q

from core.models import Advertiser, Dispatch, PropertyRequest
from core.services import dispatch_log

PLACEHOLDER_EMAIL_DOMAIN = "@sem-email.local"


def partner_candidates():
    """Anunciantes que podem receber encomendas: publicados, com o recurso marcado e e-mail real."""
    return (
        Advertiser.objects.alive()
        .filter(is_published=True, receives_property_requests=True)
        .exclude(Q(email="") | Q(email__endswith=PLACEHOLDER_EMAIL_DOMAIN))
    )


def partner_dispatches():
    """Linhas de ``Dispatch`` dos e-mails de encomenda enviados a parceiros."""
    return Dispatch.objects.filter(
        kind=dispatch_log.KIND_PROPERTY_REQUEST_PARTNER,
        source_type=dispatch_log.SOURCE_TYPES["PropertyRequest"],
    )


def requests_sent_to(advertiser):
    """Encomendas que chegaram ao anunciante (e-mail aceito pelo provedor)."""
    sent = partner_dispatches().filter(advertiser=advertiser, status=Dispatch.Status.SENT).values("source_id")
    return PropertyRequest.objects.alive().filter(pk__in=sent)


def sent_counts_by_advertiser(request_filter: Q, advertiser_ids) -> tuple[dict, int]:
    """
    Encomendas que chegaram a cada anunciante, entre as que passam no filtro

    Args:
        request_filter: filtro sobre ``PropertyRequest`` (ex.: período de criação)
        advertiser_ids: anunciantes considerados

    Returns:
        ({advertiser_id: encomendas}, encomendas distintas que chegaram a algum deles)
    """
    request_ids = PropertyRequest.objects.alive().filter(request_filter).values("pk")
    rows = partner_dispatches().filter(
        status=Dispatch.Status.SENT, advertiser_id__in=advertiser_ids, source_id__in=request_ids
    )
    per_advertiser = dict(
        rows.order_by()
        .values("advertiser_id")
        .annotate(total=Count("source_id", distinct=True))
        .values_list("advertiser_id", "total")
    )
    distinct = rows.order_by().values("source_id").distinct().count()
    return per_advertiser, distinct
