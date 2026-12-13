"""Miniaturas de fotos de imóveis.

Só a capa de cada imóvel ganha miniatura; o restante das fotos de anunciantes
integrados por XML é exibido direto da URL do anunciante.
"""

from __future__ import annotations

import logging
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)

THUMB_SIZE = (480, 320)
DOWNLOAD_TIMEOUT = 30


def make_thumbnail(content: bytes, size: tuple[int, int] = THUMB_SIZE) -> ContentFile | None:
    """
    Gera a miniatura JPEG a partir dos bytes de uma imagem

    Args:
        content: bytes da imagem original
        size: largura e altura máximas

    Returns:
        ContentFile pronto para salvar em um ImageField, ou None se a imagem for inválida
    """
    try:
        from PIL import Image

        img = Image.open(BytesIO(content))
        # JPEG: decodifica já reduzido (escala 1/2, 1/4 ou 1/8, nunca menor que ``size``).
        # Uma foto de 4000x3000 decodificada inteira ocupa 36 MB; assim fica em torno de 1 MB.
        img.draft("RGB", size)
        img = img.convert("RGB")
        img.thumbnail(size)
        out = BytesIO()
        img.save(out, format="JPEG", quality=82, optimize=True)
        return ContentFile(out.getvalue(), name="thumb.jpg")
    except Exception:  # noqa: BLE001 - miniatura é opcional, nunca derruba o fluxo
        logger.warning("Falha ao gerar miniatura", exc_info=True)
        return None


def download(url: str, timeout: int = DOWNLOAD_TIMEOUT) -> bytes | None:
    """Baixa a imagem externa; None em qualquer falha."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "portal-api"})  # noqa: S310 - URL do anunciante
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL do anunciante
            return resp.read()
    except Exception:  # noqa: BLE001 - foto externa indisponível não é erro fatal
        logger.warning("Falha ao baixar imagem %s", url, exc_info=True)
        return None


def ensure_cover_thumbnail(photo) -> bool:
    """
    Garante a miniatura da foto de capa (hospedada ou externa)

    Args:
        photo: PropertyPhoto marcada como capa

    Returns:
        True se a miniatura existe ao final
    """
    if photo.thumbnail:
        return True
    if photo.image:
        photo.image.open("rb")
        content = photo.image.read()
        photo.image.close()
    elif photo.source_url:
        content = download(photo.source_url)
    else:
        return False
    if not content:
        return False
    thumb = make_thumbnail(content)
    if thumb is None:
        return False
    photo.thumbnail.save(thumb.name, thumb, save=True)
    return True


def generate_cover_thumbnails(
    photos, workers: int = 3, timeout: int = 15, progress=None, batch: int = 200, failed=None
) -> tuple[int, int]:
    """
    Gera a miniatura de várias capas: download, redimensionamento e upload em threads

    O banco é atualizado só pela thread que chamou, em lotes: as threads não abrem
    conexão própria (o MySQL do Railway aceita poucas conexões). Poucas threads de
    propósito: cada foto decodificada fica inteira na memória enquanto é reduzida, e o
    gargalo é a rede, não a CPU.

    Args:
        fotos: PropertyPhoto de capa sem miniatura (com ``property`` carregado)
        workers: downloads em paralelo
        timeout: segundos por download
        progresso: função ``(feitas, total, ok, falhas, restante_s)`` chamada a cada 100
        lote: tamanho do ``bulk_update``
        failed: lista que recebe as fotos cuja miniatura não saiu (download ou imagem inválida)

    Returns:
        (geradas, falhas)
    """
    from core.models import PropertyPhoto

    photos = list(photos)
    total = len(photos)
    if not total:
        return 0, 0
    field = PropertyPhoto._meta.get_field("thumbnail")
    ok = failures = 0
    pending = []
    start = time.monotonic()

    def process(photo):
        # Qualquer problema (download, imagem inválida, storage) devolve a foto sem nome:
        # quem chamou decide o que fazer com o imóvel.
        try:
            if photo.image:
                with photo.image.open("rb") as f:
                    content = f.read()
            else:
                content = download(photo.source_url, timeout=timeout) if photo.source_url else None
            thumb = make_thumbnail(content) if content else None
            if thumb is None:
                return photo, None
            return photo, field.storage.save(field.generate_filename(photo, thumb.name), thumb)
        except Exception:  # noqa: BLE001 - uma foto com problema não interrompe as demais
            logger.warning("Falha ao gerar miniatura de %s", photo.pk, exc_info=True)
            return photo, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(process, foto) for foto in photos]
        for n, future in enumerate(as_completed(futures), 1):
            photo, name = future.result()
            if name:
                photo.thumbnail.name = name
                pending.append(photo)
                ok += 1
            else:
                failures += 1
                if failed is not None:
                    failed.append(photo)
            if len(pending) >= batch:
                PropertyPhoto.objects.bulk_update(pending, ["thumbnail"], batch_size=batch)
                pending = []
            if progress and (n % 100 == 0 or n == total):
                progress(n, total, ok, failures, (time.monotonic() - start) / n * (total - n))
    if pending:
        PropertyPhoto.objects.bulk_update(pending, ["thumbnail"], batch_size=batch)
    return ok, failures
