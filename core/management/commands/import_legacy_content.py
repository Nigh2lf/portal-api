"""import_legacy_content — dicas (``dica``) e posts do blog WordPress do legado.

Idempotente por ``legacy_id``: rodar de novo atualiza título, texto e datas.

- Dicas: banco do portal legado (``DB_PORTAL_ANTIGO_*``), tabela ``dica``. Valem para todos
  os portais (``portal`` nulo), como no legado.
- Blog: banco WordPress ``blogportal``, que fica em outro servidor e tem usuário próprio:
  ``DB_BLOG_ANTIGO_HOST``, ``DB_BLOG_ANTIGO_USER``, ``DB_BLOG_ANTIGO_PASSWORD``,
  ``DB_BLOG_ANTIGO_NAME`` (padrão ``blogportal``) e ``DB_BLOG_ANTIGO_PORT``. Sem o host,
  o blog é pulado. Só posts publicados; a imagem destacada é baixada para o storage.

    python manage.py import_legacy_content
    python manage.py import_legacy_content --only tips
    python manage.py import_legacy_content --only blog --blog-portal petropolis
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify

from core.models import BlogPost, Portal, Tip
from core.services.images import download

LEGACY_TZ = ZoneInfo("America/Sao_Paulo")
WP_UPLOADS_BASE = "https://www.petropolisimoveis.com.br/blog/wp-content/uploads/"


def aware(value):
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return timezone.make_aware(value, LEGACY_TZ) if timezone.is_naive(value) else value


def autop(text: str) -> str:
    """Parágrafos à moda do ``wpautop``: o WordPress guarda o texto sem <p> e quebra na exibição."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not text or re.search(r"<p[\s>]", text, re.I):
        return text
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    return "\n".join(b if re.match(r"<(h\d|ul|ol|blockquote|figure|table|div)", b, re.I) else f"<p>{b.replace(chr(10), '<br>')}</p>" for b in blocks)


def connect(host, port, user, password, name):
    import MySQLdb

    return MySQLdb.connect(
        host=host, port=int(port or 3306), user=user, passwd=password, db=name, charset="utf8mb4", connect_timeout=20
    )


def fetch(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r, strict=False)) for r in cur.fetchall()]
    finally:
        cur.close()


class Command(BaseCommand):
    help = "Importa as dicas e os posts do blog do legado."

    def add_arguments(self, parser):
        parser.add_argument("--only", choices=["tips", "blog"], help="Só uma das partes.")
        parser.add_argument("--blog-portal", help="Slug do portal dos posts. Padrão: todos os portais.")
        parser.add_argument("--skip-images", action="store_true", help="Não baixa as imagens destacadas.")

    def handle(self, *args, **options):
        if options["only"] in (None, "tips"):
            self.import_tips()
        if options["only"] in (None, "blog"):
            portal = None
            if options["blog_portal"]:
                portal = Portal.objects.filter(slug=options["blog_portal"]).first()
                if portal is None:
                    raise CommandError(f"Portal {options['blog_portal']} não encontrado.")
            self.import_blog(portal, options["skip_images"])

    # ------------------------------------------------------------------ dicas
    def import_tips(self):
        cfg = settings.LEGACY_DB
        if not cfg.get("host"):
            self.stdout.write(self.style.WARNING("Dicas: DB_PORTAL_ANTIGO_HOST vazio; pulado."))
            return
        conn = connect(cfg["host"], cfg["port"], cfg["user"], cfg["password"], cfg["name"])
        try:
            rows = fetch(conn, "SELECT Id_dica, Titulo, Descricao, Ativo, DataPublicacao FROM dica ORDER BY Id_dica")
        finally:
            conn.close()
        created = 0
        for order, r in enumerate(rows):
            _tip, was_created = Tip.objects.update_or_create(
                legacy_id=r["Id_dica"],
                defaults={
                    "portal": None,
                    "title": (r["Titulo"] or "").strip()[:150] or f"Dica {r['Id_dica']}",
                    "body": (r["Descricao"] or "").strip(),
                    "is_active": bool(r["Ativo"]),
                    "published_at": aware(r["DataPublicacao"]),
                    "sort_order": order,
                },
            )
            created += int(was_created)
        self.stdout.write(self.style.SUCCESS(f"Dicas: {len(rows)} lidas, {created} novas."))

    # ------------------------------------------------------------------- blog
    def import_blog(self, portal, skip_images):
        host = os.getenv("DB_BLOG_ANTIGO_HOST", "")
        if not host:
            self.stdout.write(self.style.WARNING("Blog: DB_BLOG_ANTIGO_HOST vazio; pulado."))
            return
        conn = connect(
            host,
            os.getenv("DB_BLOG_ANTIGO_PORT", "3306"),
            os.getenv("DB_BLOG_ANTIGO_USER", ""),
            os.getenv("DB_BLOG_ANTIGO_PASSWORD", ""),
            os.getenv("DB_BLOG_ANTIGO_NAME", "blogportal"),
        )
        try:
            posts = fetch(
                conn,
                "SELECT p.ID, p.post_name, p.post_title, p.post_content, p.post_excerpt, p.post_date, u.display_name "
                "FROM wp_posts p LEFT JOIN wp_users u ON u.ID = p.post_author "
                "WHERE p.post_type = 'post' AND p.post_status = 'publish' ORDER BY p.ID",
            )
            files = {
                r["post_id"]: r["meta_value"]
                for r in fetch(
                    conn,
                    "SELECT t.post_id, f.meta_value FROM wp_postmeta t "
                    "JOIN wp_postmeta f ON f.post_id = t.meta_value AND f.meta_key = '_wp_attached_file' "
                    "WHERE t.meta_key = '_thumbnail_id'",
                )
            }
        finally:
            conn.close()

        created = images = 0
        for r in posts:
            body = autop(r["post_content"])
            excerpt = strip_tags(r["post_excerpt"] or body).strip()
            excerpt = re.sub(r"\s+", " ", excerpt)[:397]
            post = BlogPost.objects.filter(legacy_id=r["ID"]).first()
            if post is None:
                post = BlogPost(legacy_id=r["ID"], slug=self.unique_slug(r["post_name"] or r["post_title"], r["ID"]))
                created += 1
            post.portal = portal
            post.title = (r["post_title"] or "").strip()[:200] or f"Post {r['ID']}"
            post.body = body
            post.excerpt = excerpt + ("..." if len(excerpt) == 397 else "")
            post.author_name = (r["display_name"] or "")[:100]
            post.published_at = aware(r["post_date"])
            post.is_published = True
            post.save()
            image = files.get(r["ID"])
            if image and not post.cover_image and not skip_images:
                content = download(f"{WP_UPLOADS_BASE}{image}")
                if content:
                    post.cover_image.save(f"{post.slug}-{os.path.basename(image)}", ContentFile(content), save=True)
                    images += 1
                else:
                    self.stdout.write(self.style.WARNING(f"  imagem não baixada: {image}"))
        self.stdout.write(self.style.SUCCESS(f"Blog: {len(posts)} posts, {created} novos, {images} imagens baixadas."))

    @staticmethod
    def unique_slug(text, legacy_id):
        base = slugify(text)[:200] or f"post-{legacy_id}"
        slug, n = base, 2
        while BlogPost.objects.filter(slug=slug).exists():
            slug = f"{base}-{n}"
            n += 1
        return slug
