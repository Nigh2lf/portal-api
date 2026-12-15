"""Confere o cache configurado em ``CACHES`` (Valkey/Redis ou os locais).

Rode no servidor depois de apontar ``REDIS_URL`` para o ElastiCache, antes de reiniciar
o serviço: o cache fica numa VPC, então só de dentro dela dá para saber se responde.

    python manage.py check_cache

O ElastiCache Serverless roda em modo cluster: comando de uma chave só é roteado para o
shard certo, mas comando de várias chaves (``MGET``/``MSET``) exige que todas caiam no
mesmo slot, senão o servidor responde ``CROSSSLOT``. Por isso o alias ``cache_versions``
usa o prefixo ``{portal:versions}`` — a chave entre chaves é a parte que decide o slot.
O teste abaixo cobre os dois casos com as chaves reais do ``core/services/public_cache.py``.
"""

from __future__ import annotations

import time
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import caches
from django.core.management.base import BaseCommand, CommandError

# Chaves espalhadas de propósito: em cluster cada uma cai num slot diferente, então um
# cliente que não seguisse o redirecionamento (``MOVED``) quebraria aqui.
SAMPLE_KEYS = 20


def endpoint(location):
    """
    Esconde a senha da URL do cache

    Args:
        location: ``LOCATION`` do alias

    Returns:
        ``esquema://host:porta`` ou o valor original quando não é URL
    """
    try:
        parts = urlsplit(location if isinstance(location, str) else location[0])
    except (AttributeError, IndexError, ValueError):
        return str(location)
    return f"{parts.scheme}://{parts.hostname}:{parts.port}" if parts.hostname else str(location)


class Command(BaseCommand):
    help = "Testa os caches configurados (grava, lê e apaga) e mostra o tempo de resposta."

    def add_arguments(self, parser):
        parser.add_argument("--keep", action="store_true", help="Não apaga as chaves de teste.")

    def handle(self, *args, **options):
        failures = []
        for alias in ("default", "cache_versions"):
            config = settings.CACHES.get(alias, {})
            backend = config.get("BACKEND", "").rsplit(".", 1)[-1]
            self.stdout.write(f"\n[{alias}] {backend} em {endpoint(config.get('LOCATION', '-'))}")
            try:
                self._check(alias, keep=options["keep"])
            except Exception as exc:  # noqa: BLE001 - o relatório é o resultado do comando
                failures.append(f"{alias}: {exc}")
                self.stdout.write(self.style.ERROR(f"  FALHOU: {type(exc).__name__}: {exc}"))
        self._server_info()
        if failures:
            raise CommandError("Cache com problema -> " + " | ".join(failures))
        self.stdout.write(self.style.SUCCESS("\nCache respondendo."))

    def _check(self, alias, *, keep):
        cache = caches[alias]
        keys = [f"check_cache:{n}" for n in range(SAMPLE_KEYS)]
        values = {key: f"v{n}" for n, key in enumerate(keys)}

        start = time.perf_counter()
        cache.set(keys[0], "ping", 60)
        read = cache.get(keys[0])
        elapsed = (time.perf_counter() - start) * 1000
        if read != "ping":
            raise RuntimeError(f"gravou 'ping' e leu {read!r}")
        self.stdout.write(f"  set+get: ok ({elapsed:.1f} ms ida e volta)")

        # Uma chave de cada vez, em slots diferentes: é assim que o cache de dados trabalha.
        for key, value in values.items():
            cache.set(key, value, 60)
        missing = [key for key, value in values.items() if cache.get(key) != value]
        if missing:
            raise RuntimeError(f"{len(missing)} de {SAMPLE_KEYS} chaves não voltaram: {missing[:3]}")
        self.stdout.write(f"  {SAMPLE_KEYS} chaves em slots diferentes: ok")

        # Várias chaves num comando só (MGET/MSET): o que o public_cache faz com as versões.
        cache.set_many(values, 60)
        got = cache.get_many(keys)
        if len(got) != SAMPLE_KEYS:
            raise RuntimeError(f"set_many/get_many devolveu {len(got)} de {SAMPLE_KEYS} (CROSSSLOT?)")
        self.stdout.write("  set_many+get_many: ok")

        if not keep:
            for key in keys:
                cache.delete(key)
            self.stdout.write("  chaves de teste apagadas")

    def _server_info(self):
        """Mostra versão e modo do servidor, quando o backend tem cliente próprio (Redis/Valkey)."""
        try:
            client = caches["default"]._cache.get_client()  # noqa: SLF001 - só para o diagnóstico
            info = client.info("server")
            cluster = client.info("cluster").get("cluster_enabled", 0)
        except Exception:  # noqa: BLE001 - backend local não tem cliente; não é erro
            return
        mode = "cluster" if cluster else "um nó"
        name = info.get("valkey_version") or info.get("redis_version", "?")
        self.stdout.write(f"\nServidor: {info.get('server_name', 'redis')} {name} ({mode})")
