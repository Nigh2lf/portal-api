"""Endereços públicos dos portais, usados nos links dos e-mails e no reset de senha."""

from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings


def _bare(host: str) -> str:
    host = (host or "").strip().lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def portal_hosts(portal) -> set[str]:
    """Domínio principal e extras do portal, sem ``www.`` e sem porta."""
    hosts = {_bare(portal.domain)}
    hosts.update(_bare(h) for h in (portal.extra_domains or []) if isinstance(h, str))
    hosts.discard("")
    return hosts


def portal_site_url(portal) -> str:
    """URL pública do portal, sem barra final (ex.: ``https://petropolisimoveis.com.br``)."""
    return f"https://{portal.domain.strip().rstrip('/')}"


def absolute_media_url(file_field) -> str:
    """URL absoluta de um arquivo (S3 já devolve absoluta; em dev completa com ``SITE_MEDIA_BASE_URL``)."""
    if not file_field:
        return ""
    try:
        url = file_field.url
    except Exception:  # noqa: BLE001 - arquivo sem storage configurado
        return ""
    if url.startswith(("http://", "https://")):
        return url
    base = getattr(settings, "SITE_MEDIA_BASE_URL", "").rstrip("/")
    return f"{base}{url}" if base else ""


def trusted_site_url(raw_url: str):
    """
    Valida uma URL de site enviada pelo front (ex.: o host em que o visitante está)

    Args:
        raw_url: ``https://host`` informado pelo portal-web

    Returns:
        (url sem barra final, Portal) se o host for de um portal ativo (ou ``localhost`` com DEBUG);
        (None, None) caso contrário. Evita que o link de reset de senha aponte para outro site.
    """
    from core.models import Portal

    if not raw_url:
        return None, None
    parts = urlsplit(raw_url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None, None
    host = _bare(parts.hostname)
    base = f"{parts.scheme}://{parts.netloc}".rstrip("/")
    if settings.DEBUG and host in ("localhost", "127.0.0.1"):
        return base, None
    if parts.scheme != "https":
        return None, None
    for portal in Portal.objects.filter(is_active=True).only("id", "domain", "extra_domains", "name", "email", "logo"):
        if host in portal_hosts(portal):
            return base, portal
    return None, None
