"""Limite de requisições que não derruba a API quando o cache não responde.

O DRF conta as requisições no cache ``default``. Com o cache em memória do processo isso
nunca falhava; com Valkey/Redis (``REDIS_URL``) passa a ser uma chamada de rede, e um
soluço dela não pode virar erro 500 numa página pública. Aqui, cache fora do ar =
requisição liberada: é melhor perder o limite por alguns segundos do que tirar o site do ar.

O ganho de contar no Valkey é que o limite passa a valer para a API inteira: em memória
cada worker tinha a sua conta, e o limite real era o configurado vezes o número de workers.
"""

from __future__ import annotations

import logging

from rest_framework import throttling

logger = logging.getLogger(__name__)


class FailOpenMixin:
    """Libera a requisição quando o cache do contador não responde."""

    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception:  # noqa: BLE001 - cache fora do ar não pode derrubar a requisição
            logger.warning("throttling: cache indisponível, requisição liberada", exc_info=True)
            return True


class AnonRateThrottle(FailOpenMixin, throttling.AnonRateThrottle):
    pass


class UserRateThrottle(FailOpenMixin, throttling.UserRateThrottle):
    pass


class ScopedRateThrottle(FailOpenMixin, throttling.ScopedRateThrottle):
    pass
