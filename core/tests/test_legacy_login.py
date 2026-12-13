"""Login com a senha do portal legado (md5) no primeiro acesso: ``core.backends.LegacyPasswordBackend``."""

from __future__ import annotations

import hashlib

import pytest

from core.models import Advertiser, City, Plan, Portal, State, User

LOGIN_URL = "/api/v1/auth/login/"


def md5_upper(raw: str) -> str:
    return hashlib.md5(raw.encode()).hexdigest().upper()  # noqa: S324 - convenção do front


@pytest.fixture
def migrated_advertiser(db):
    """Anunciante vindo do import_legacy: usuário com senha aleatória e md5 do legado guardado."""
    state = State.objects.create(code="RJ", name="Rio de Janeiro")
    city = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    portal = Portal.objects.create(
        slug="petropolis", name="Petrópolis Imóveis", domain="petropolis.test", main_city=city,
        email="contato@petropolis.test", seo_title="t", seo_description="d",
    )
    plan = Plan.objects.create(name="Básico", slug="basico", property_limit=10, photo_limit=10)
    user = User.objects.create_user(email="ana@x.test", password=md5_upper("aleatoria-que-ninguem-sabe"))
    return Advertiser.objects.create(
        user=user, portal=portal, plan=plan, type=Advertiser.Type.AGENCY, name="Ana", slug="ana",
        email="ana@x.test", legacy_password_md5=hashlib.md5(b"senha-antiga").hexdigest(),  # noqa: S324
    )


def test_legacy_password_logs_in_and_becomes_django_hash(api_client, migrated_advertiser):
    r = api_client.post(LOGIN_URL, {"email": "ana@x.test", "password": md5_upper("senha-antiga")}, format="json")

    assert r.status_code == 200, r.content
    migrated_advertiser.refresh_from_db()
    assert migrated_advertiser.legacy_password_md5 == ""
    assert migrated_advertiser.user.check_password(md5_upper("senha-antiga"))
    # Segundo login já passa pelo hash normal.
    r = api_client.post(LOGIN_URL, {"email": "ana@x.test", "password": md5_upper("senha-antiga")}, format="json")
    assert r.status_code == 200


def test_wrong_password_does_not_log_in(api_client, migrated_advertiser):
    r = api_client.post(LOGIN_URL, {"email": "ana@x.test", "password": md5_upper("outra")}, format="json")

    assert r.status_code == 401
    migrated_advertiser.refresh_from_db()
    assert migrated_advertiser.legacy_password_md5 != ""


def test_password_change_clears_legacy_password(api_client, migrated_advertiser):
    user = migrated_advertiser.user
    user.set_password(md5_upper("nova"))
    user.save(update_fields=["password"])

    migrated_advertiser.refresh_from_db()
    assert migrated_advertiser.legacy_password_md5 == ""
    r = api_client.post(LOGIN_URL, {"email": "ana@x.test", "password": md5_upper("senha-antiga")}, format="json")
    assert r.status_code == 401
