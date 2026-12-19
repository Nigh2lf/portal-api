"""Características: catálogo curado, sinônimos, texto livre do feed e lista de rejeitadas (D19)."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from core.models import (
    Advertiser,
    City,
    Feature,
    Menu,
    Permission,
    Plan,
    Portal,
    Profile,
    ProfilePermission,
    Property,
    PropertyType,
    RejectedFeature,
    State,
    UserProfile,
)
from xml_import.formats.base import property_record
from xml_import.services.apply import Applier
from xml_import.services.features import link_rejected_feature, sync_rejected_features

PROPERTY = Feature.Scope.PROPERTY
CONDOMINIUM = Feature.Scope.CONDOMINIUM


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def advertiser(db):
    state = State.objects.create(code="RJ", name="Rio de Janeiro")
    city = City.objects.create(state=state, name="Petrópolis", slug="petropolis")
    portal = Portal.objects.create(
        slug="petropolis",
        name="Petrópolis Imóveis",
        domain="petropolis.test",
        main_city=city,
        email="contato@petropolis.test",
        seo_title="t",
        seo_description="d",
    )
    plan = Plan.objects.create(name="Básico", slug="basico", property_limit=100, photo_limit=10)
    PropertyType.objects.create(name="Casa", slug="casa")
    return Advertiser.objects.create(
        portal=portal,
        plan=plan,
        type=Advertiser.Type.AGENCY,
        name="Ana",
        slug="ana",
        email="ana@x.test",
        is_published=True,
    )


@pytest.fixture
def catalog(db):
    """Catálogo do site: Piscina e Varanda (imóvel), Segurança 24 hs (condomínio)."""
    return {
        "piscina": Feature.objects.create(scope=PROPERTY, name="Piscina", slug="piscina", legacy_id=1),
        "varanda": Feature.objects.create(
            scope=PROPERTY, name="Varanda", slug="varanda", legacy_id=2, import_aliases=["Balcony"]
        ),
        "seguranca": Feature.objects.create(
            scope=CONDOMINIUM, name="Segurança 24 hs", slug="seguranca-24-hs", legacy_id=3
        ),
    }


@pytest.fixture
def feature_api(admin_user):
    """Cliente autenticado como admin com READ e UPDATE em ``feature``."""
    menu = Menu.objects.create(name="Características", view="feature")
    profile = Profile.objects.create(name="Admin")
    for kind in ("READ", "UPDATE"):
        perm = Permission.objects.create(menu=menu, name=f"feature {kind}", type=kind)
        ProfilePermission.objects.create(profile=profile, permission=perm)
    UserProfile.objects.create(user=admin_user, profile=profile)
    client = APIClient()
    client.force_authenticate(admin_user)
    return client


def _feed(code="A1", infra_imovel=(), infra_condominio=()):
    return [
        property_record(
            codigo=code,
            cidade="Petrópolis",
            uf="RJ",
            tipo="Casa",
            preco_venda="250000",
            infra_imovel=list(infra_imovel),
            infra_condominio=list(infra_condominio),
        )
    ]


def _names(prop):
    return sorted(f.name for f in prop.features.all())


# ------------------------------------------------------------------ importação


def test_import_links_catalog_and_keeps_unknown_as_text(advertiser, catalog):
    feed = _feed(
        infra_imovel=["piscina", "Balcony", "3 Canil(s)", "3 canil(s)"],
        infra_condominio=["Segurança 24h", "Seguranca 24 HS"],
    )

    Applier(advertiser).run(feed)

    prop = Property.objects.get(reference_code="A1")
    # Nome sem acento/maiúsculas e sinônimo casam com o catálogo.
    assert _names(prop) == ["Piscina", "Segurança 24 hs", "Varanda"]
    assert prop.extra_features == ["3 Canil(s)"]
    assert prop.extra_condominium_features == ["Segurança 24h"]
    # A importação não cria característica.
    assert Feature.objects.count() == 3


def test_same_name_only_matches_within_its_scope(advertiser, catalog):
    Applier(advertiser).run(_feed(infra_condominio=["Piscina"]))

    prop = Property.objects.get(reference_code="A1")
    assert _names(prop) == []
    assert prop.extra_condominium_features == ["Piscina"]


def test_reimporting_same_feed_changes_nothing(advertiser, catalog):
    feed = _feed(infra_imovel=["Piscina", "Lareira"])
    Applier(advertiser).run(feed)

    result = Applier(advertiser).run(feed)

    assert result.changed == []
    assert result.unchanged == 1


def test_inactive_feature_does_not_match(advertiser, catalog):
    Feature.objects.filter(pk=catalog["piscina"].pk).update(is_active=False)

    Applier(advertiser).run(_feed(infra_imovel=["Piscina"]))

    prop = Property.objects.get(reference_code="A1")
    assert _names(prop) == []
    assert prop.extra_features == ["Piscina"]


# ------------------------------------------------------------------ rejeitadas


def test_sync_counts_properties_per_rejected_name(advertiser, catalog):
    applier = Applier(advertiser)
    applier.run(
        _feed("A1", infra_imovel=["Lareira"], infra_condominio=["Segurança 24h"])
        + _feed("A2", infra_imovel=["lareira", "Jardim"])
    )

    assert sync_rejected_features() == 3

    rows = {(r.scope, r.name): r.properties_count for r in RejectedFeature.objects.all()}
    assert rows == {
        (PROPERTY, "Lareira"): 2,
        (PROPERTY, "Jardim"): 1,
        (CONDOMINIUM, "Segurança 24h"): 1,
    }

    # Nome que some dos imóveis sai da lista.
    Property.objects.filter(reference_code="A2").update(extra_features=[])
    sync_rejected_features()
    assert not RejectedFeature.objects.filter(name="Jardim").exists()
    assert RejectedFeature.objects.get(name="Lareira").properties_count == 1


def test_link_rejected_turns_name_into_alias_and_relinks_properties(advertiser, catalog):
    Applier(advertiser).run(_feed(infra_condominio=["Segurança 24h", "Ronda noturna"]))
    sync_rejected_features()
    rejected = RejectedFeature.objects.get(name="Segurança 24h")

    moved = link_rejected_feature(rejected, catalog["seguranca"])

    assert moved == 1
    catalog["seguranca"].refresh_from_db()
    assert catalog["seguranca"].import_aliases == ["Segurança 24h"]
    prop = Property.objects.get(reference_code="A1")
    assert _names(prop) == ["Segurança 24 hs"]
    assert prop.extra_condominium_features == ["Ronda noturna"]
    assert not RejectedFeature.objects.filter(name="Segurança 24h").exists()
    # A importação seguinte reconhece o nome e não mexe mais no imóvel.
    result = Applier(advertiser).run(_feed(infra_condominio=["Segurança 24h", "Ronda noturna"]))
    assert result.changed == []


def test_link_rejected_refuses_other_scope(advertiser, catalog):
    Applier(advertiser).run(_feed(infra_condominio=["Segurança 24h"]))
    sync_rejected_features()

    with pytest.raises(ValueError, match="escopos diferentes"):
        link_rejected_feature(RejectedFeature.objects.get(), catalog["piscina"])


def test_api_lists_and_links_rejected(advertiser, catalog, feature_api):
    Applier(advertiser).run(_feed(infra_imovel=["Sacada"]))
    sync_rejected_features()
    rejected = RejectedFeature.objects.get()

    listing = feature_api.get("/api/v1/rejected-features/", {"scope": "PROPERTY"})
    assert listing.status_code == 200
    assert [r["name"] for r in listing.json()["data"]["results"]] == ["Sacada"]

    response = feature_api.post(
        f"/api/v1/rejected-features/{rejected.pk}/link/",
        {"feature": str(catalog["varanda"].pk)},
        format="json",
    )

    assert response.status_code == 200, response.content
    assert response.json()["data"]["properties_linked"] == 1
    catalog["varanda"].refresh_from_db()
    assert catalog["varanda"].import_aliases == ["Balcony", "Sacada"]
    assert feature_api.post("/api/v1/rejected-features/", {}, format="json").status_code == 405


def test_api_refuses_alias_owned_by_another_feature(catalog, feature_api):
    response = feature_api.patch(
        f"/api/v1/features/{catalog['piscina'].pk}/", {"import_aliases": ["balcony"]}, format="json"
    )

    assert response.status_code == 400
    assert "Varanda" in str(response.json()["error"])


# ------------------------------------------------------------------ limpeza


def test_prune_keeps_curated_and_turns_links_into_text(advertiser, catalog, admin_user, tmp_path):
    imported = Feature.objects.create(scope=PROPERTY, name="Lareira", slug="lareira")
    duplicate = Feature.objects.create(scope=PROPERTY, name="Balcony", slug="balcony")
    by_admin = Feature.objects.create(
        scope=PROPERTY, name="Adega", slug="adega", created_by=admin_user
    )
    Applier(advertiser).run(_feed())
    prop = Property.objects.get(reference_code="A1")
    prop.features.set([catalog["piscina"], imported, duplicate, by_admin])
    backup = tmp_path / "removidas.csv"

    out = StringIO()
    call_command("prune_import_features", "--dry-run", stdout=out)
    assert Feature.objects.count() == 6
    assert "Características a remover: 2" in out.getvalue()

    call_command("prune_import_features", "--backup", str(backup), stdout=StringIO())

    assert sorted(Feature.objects.values_list("name", flat=True)) == [
        "Adega",
        "Piscina",
        "Segurança 24 hs",
        "Varanda",
    ]
    prop.refresh_from_db()
    # "Balcony" era sinônimo de Varanda: o vínculo passa para ela; "Lareira" vira texto.
    assert _names(prop) == ["Adega", "Piscina", "Varanda"]
    assert prop.extra_features == ["Lareira"]
    assert RejectedFeature.objects.get().name == "Lareira"
    assert "Lareira" in backup.read_text(encoding="utf-8")
