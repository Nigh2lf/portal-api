"""Registro da visualização do detalhe do imóvel, sem contar o mesmo IP duas vezes seguidas.

O site abre o detalhe a cada F5; sem trava, apertar F5 enche o contador do imóvel. Aqui o
mesmo IP só conta uma vez por imóvel dentro de uma janela (``VIEW_DEDUP_WINDOW``).

A janela mora no cache: ``cache.add`` grava a chave só se ela não existir e diz se gravou
(``SET NX`` no Valkey/Redis), então a primeira requisição dentro da janela conta e as
seguintes não — de forma atômica, sem corrida entre workers. Com o cache compartilhado
(Valkey) a trava vale para a API inteira; no cache em memória vale por processo, o que basta
em dev. Cache fora do ar conta a visualização: perder a trava por uns segundos é melhor do
que perder visualizações de verdade.
"""

from __future__ import annotations

import logging

from django.core.cache import caches

from core.models import PropertyView

logger = logging.getLogger(__name__)

# Mesmo IP só conta uma vez por imóvel neste intervalo (segundos).
VIEW_DEDUP_WINDOW = 1800


def _is_first_view(property_id, ip_address) -> bool:
    """
    Diz se o IP ainda não viu este imóvel dentro da janela

    Args:
        property_id: id do imóvel
        ip_address: IP do visitante (vazio = não dá para deduplicar, então conta)

    Returns:
        ``True`` para contar; ``False`` se o mesmo IP viu o imóvel há menos de ``VIEW_DEDUP_WINDOW`` s
    """
    if not ip_address:
        return True
    key = f"view-seen:{property_id}:{ip_address}"
    try:
        return caches["default"].add(key, 1, VIEW_DEDUP_WINDOW)
    except Exception:  # noqa: BLE001 - cache fora do ar não pode fazer perder a visualização
        logger.warning(
            "property view dedup: cache indisponível, contando a visualização", exc_info=True
        )
        return True


def record_view(
    *, property_id, reference_code, advertiser_id, portal, ip_address, referer, is_mobile
):
    """
    Grava a visualização do detalhe, salvo se o mesmo IP já viu o imóvel dentro da janela

    Feita para rodar na thread de fundo (``core.services.deferred_writes.defer``): recebe só
    valores já extraídos da requisição, nunca a própria ``request``.

    Args:
        property_id: id do imóvel
        reference_code: código do imóvel no momento da visita (guardado mesmo se o imóvel for apagado)
        advertiser_id: id do anunciante
        portal: portal da visita
        ip_address: IP do visitante
        referer: página de origem (já cortada em 2000)
        is_mobile: visitante em celular
    """
    if not _is_first_view(property_id, ip_address):
        return
    PropertyView.objects.create(
        property_id=property_id,
        property_reference_code=reference_code,
        advertiser_id=advertiser_id,
        portal=portal,
        ip_address=ip_address,
        referer=referer,
        is_mobile=is_mobile,
    )
