"""Lotes da importação XML: queue, progresso, cancelamento cooperativo e endpoints do painel."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import (
    Advertiser,
    AdvertiserIntegration,
    City,
    Dispatch,
    GeneralSettings,
    Menu,
    Permission,
    Plan,
    Portal,
    Profile,
    ProfilePermission,
    State,
    UserProfile,
    XmlImportBatch,
    XmlImportRun,
)
from core.services.email.base import EmailService
from xml_import.services import batches
from xml_import.services.apply import Applier
from xml_import.services.cancellation import ImportCancelled
from xml_import.services.download import ImportFailed

Status = XmlImportBatch.Status
RunStatus = XmlImportRun.Status


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def advertisers(db):
    """Três advertisers publicados com XML active: Ana, Bia e Caio."""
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
    out = []
    for name in ("Ana", "Bia", "Caio"):
        advertiser = Advertiser.objects.create(
            portal=portal,
            plan=plan,
            type=Advertiser.Type.AGENCY,
            name=name,
            slug=name.lower(),
            email=f"{name.lower()}@x.test",
            is_published=True,
        )
        AdvertiserIntegration.objects.create(
            advertiser=advertiser, xml_url=f"https://x.test/{name.lower()}.xml", is_active=True
        )
        out.append(advertiser)
    return out


@pytest.fixture
def admin_api(admin_user):
    """Cliente autenticado como admin com CREATE e READ em ``xml_import_run``."""
    menu = Menu.objects.create(name="Importações XML", view="xml_import_run")
    profile = Profile.objects.create(name="Admin")
    for kind in ("READ", "CREATE"):
        perm = Permission.objects.create(menu=menu, name=f"xml_import_run {kind}", type=kind)
        ProfilePermission.objects.create(profile=profile, permission=perm)
    UserProfile.objects.create(user=admin_user, profile=profile)
    client = APIClient()
    client.force_authenticate(admin_user)
    return client


def _run_ok(batch, advertiser):
    now = timezone.now()
    XmlImportRun.objects.create(
        advertiser=advertiser,
        batch=batch,
        status=RunStatus.SUCCESS,
        started_at=now,
        finished_at=now,
        total_properties=5,
        valid_properties=5,
    )


def _fake_importer(mocker, effect):
    """Substitui ``import_advertiser`` no lote por ``effect(advertiser, batch, cancel_check)``."""

    def fake(
        advertiser,
        simulate=False,
        download=True,
        origin_label="manual",
        batch=None,
        cancel_check=None,
    ):
        return effect(advertiser, batch, cancel_check)

    return mocker.patch("xml_import.services.batches.import_advertiser", side_effect=fake)


# ------------------------------------------------------------------ queue


def test_create_batch_all_orders_by_last_import(advertisers):
    ana, bia, caio = advertisers
    bia.integration.last_imported_at = timezone.now() - timedelta(days=1)
    bia.integration.save()
    caio.integration.last_imported_at = timezone.now() - timedelta(days=5)
    caio.integration.save()

    batch = batches.create_batch()

    assert batch.scope == XmlImportBatch.Scope.ALL
    assert batch.status == Status.QUEUED
    assert batch.total_advertisers == 3
    # Quem nunca importou vai primeiro; depois quem está há mais tempo sem importar.
    assert batch.advertiser_ids == [str(ana.pk), str(caio.pk), str(bia.pk)]


def test_advertiser_queue_ignores_without_xml(advertisers):
    ana, bia, _ = advertisers
    bia.integration.is_active = False
    bia.integration.save()
    ghost = uuid.uuid4()

    queue, invalid = batches.advertiser_queue([ana.pk, bia.pk, ghost])

    assert [a.pk for a in queue] == [ana.pk]
    assert invalid == [str(bia.pk), str(ghost)]


def test_create_batch_without_advertisers(db):
    with pytest.raises(batches.EmptyBatch):
        batches.create_batch()


# ------------------------------------------------------------------ execução


def test_run_batch_success(advertisers, mocker):
    _fake_importer(mocker, lambda advertiser, batch, _c: _run_ok(batch, advertiser))
    batch = batches.create_batch()

    summary = batches.run_batch(batch.pk, lock_wait=0)

    batch.refresh_from_db()
    assert summary["importados"] == 3
    assert batch.status == Status.SUCCESS
    assert (batch.done, batch.ok, batch.failed, batch.cancelled) == (3, 3, 0, 0)
    assert batch.finished_at is not None and batch.current_advertiser is None
    assert batch.runs.count() == 3


def test_run_batch_with_failure_is_partial(advertisers, mocker):
    def effect(advertiser, batch, _c):
        if advertiser.name == "Bia":
            raise ImportFailed("Feed sem imóveis: nada foi alterado.")
        _run_ok(batch, advertiser)

    _fake_importer(mocker, effect)
    batch = batches.create_batch()

    batches.run_batch(batch.pk, lock_wait=0)

    batch.refresh_from_db()
    assert batch.status == Status.PARTIAL
    assert (batch.ok, batch.failed) == (2, 1)
    assert "Bia: Feed sem imóveis" in batch.error_message


def test_run_batch_all_failures(advertisers, mocker):
    def effect(advertiser, batch, _c):
        raise ImportFailed("fora do ar")

    _fake_importer(mocker, effect)
    batch = batches.create_batch()
    batches.run_batch(batch.pk, lock_wait=0)
    batch.refresh_from_db()
    assert batch.status == Status.FAILED


def test_cron_skips_imported_today_and_respects_window(advertisers, mocker):
    ana, bia, caio = advertisers
    ana.integration.last_imported_at = timezone.now()
    ana.integration.save()
    _fake_importer(mocker, lambda advertiser, batch, _c: _run_ok(batch, advertiser))
    # Janela já encerrada: ninguém novo começa.
    batch = batches.create_batch(
        origin=XmlImportBatch.Origin.CRON, deadline_at=timezone.now() - timedelta(minutes=1)
    )

    summary = batches.run_batch(batch.pk, lock_wait=0)

    batch.refresh_from_db()
    assert summary == {
        "importados": 0,
        "falhas": 0,
        "ja_importados_hoje": 1,
        "para_proxima_noite": 2,
        "cancelados": 0,
    }
    assert batch.status == Status.SUCCESS
    assert batch.skipped == 3
    assert set(batch.runs.values_list("status", flat=True)) == {RunStatus.SKIPPED}


# ------------------------------------------------------------------ e-mails do lote


class _CapturingService(EmailService):
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return True


@pytest.fixture
def outbox(mocker):
    service = _CapturingService()
    mocker.patch("core.services.services_emails.get_email_service", return_value=service)
    return service.messages


def _notify(enabled=True, email="equipe@x.test"):
    config = GeneralSettings.load()
    config.xml_import_notify_enabled = enabled
    config.xml_import_notify_email = email
    config.save()


def test_run_batch_sends_start_and_summary_per_advertiser(advertisers, mocker, outbox):
    _notify()

    def effect(advertiser, batch, _c):
        if advertiser.name == "Bia":
            raise ImportFailed("Feed sem imóveis: nada foi alterado.")
        _run_ok(batch, advertiser)
        return {
            "total_feed": 7,
            "novos": 2,
            "alterados": 1,
            "iguais": 4,
            "excluidos": 3,
            "ignorados": 0,
            "rejeitados_sem_foto": 1,
        }

    _fake_importer(mocker, effect)
    batch = batches.create_batch()

    batches.run_batch(batch.pk, lock_wait=0)

    assert [m.to_email for m in outbox] == ["equipe@x.test", "equipe@x.test"]
    started, finished = outbox
    assert started.subject == "Importação XML iniciada (3 anunciantes)"
    assert all(name in started.html_content for name in ("Ana", "Bia", "Caio"))
    assert finished.subject == "Importação XML: Concluído com falhas (2 ok, 1 com falha)"
    html = finished.html_content
    assert html.count("Novos <strong>2</strong>") == 2
    assert "Excluídos <strong>3</strong>" in html
    assert "Feed sem imóveis" in html
    assert html.index("Ana") < html.index("Bia") < html.index("Caio")
    kinds = set(Dispatch.objects.values_list("kind", flat=True))
    assert kinds == {"import_started", "import_batch"}


def test_run_batch_without_notify_settings_sends_nothing(advertisers, mocker, outbox):
    _fake_importer(mocker, lambda advertiser, batch, _c: _run_ok(batch, advertiser))
    _notify(enabled=False)
    batches.run_batch(batches.create_batch().pk, lock_wait=0)

    _notify(enabled=True, email="")
    batches.run_batch(batches.create_batch().pk, lock_wait=0)

    assert outbox == []


def test_skipped_batch_sends_nothing(advertisers, outbox):
    _notify()
    batch = batches.cancel_batch(batches.create_batch())

    assert batches.run_batch(batch.pk, lock_wait=0) == {"pulado": "Lote não está na fila."}
    assert outbox == []


def test_unexpected_error_still_sends_summary(advertisers, mocker, outbox):
    _notify()
    mocker.patch("xml_import.services.batches._process", side_effect=RuntimeError("boom"))
    batch = batches.create_batch()

    assert batches.run_batch_safely(batch.pk) == {
        "erro": "Erro inesperado no processamento do lote."
    }

    assert [m.subject for m in outbox] == [
        "Importação XML iniciada (3 anunciantes)",
        "Importação XML: Falhou (0 ok, 0 com falha)",
    ]
    assert outbox[1].html_content.count("Não executada") == 3


# ------------------------------------------------------------------ configurações gerais


@pytest.fixture
def settings_api(admin_user):
    """Cliente admin com READ e UPDATE em ``general_settings``."""
    menu = Menu.objects.create(name="Configurações gerais", view="general_settings")
    profile = Profile.objects.create(name="Config")
    for kind in ("READ", "UPDATE"):
        perm = Permission.objects.create(menu=menu, name=f"general_settings {kind}", type=kind)
        ProfilePermission.objects.create(profile=profile, permission=perm)
    UserProfile.objects.create(user=admin_user, profile=profile)
    client = APIClient()
    client.force_authenticate(admin_user)
    return client


def test_general_settings_api(settings_api):
    url = "/api/v1/general-settings/"
    data = settings_api.get(url).json()["data"]
    assert (data["xml_import_notify_enabled"], data["xml_import_notify_email"]) == (False, "")

    r = settings_api.patch(f"{url}update/", {"xml_import_notify_enabled": True}, format="json")
    assert r.status_code == 400
    assert "xml_import_notify_email" in r.json()["error"]

    r = settings_api.patch(
        f"{url}update/",
        {
            "xml_import_notify_enabled": True,
            "xml_import_notify_email": " Rodrigo@TrustInfo.com.br ",
        },
        format="json",
    )
    assert r.status_code == 200
    assert GeneralSettings.objects.count() == 1
    config = GeneralSettings.load()
    assert (config.xml_import_notify_enabled, config.xml_import_notify_email) == (
        True,
        "rodrigo@trustinfo.com.br",
    )


def test_general_settings_requires_permission(db, user):
    client = APIClient()
    client.force_authenticate(user)
    assert client.get("/api/v1/general-settings/").status_code == 403


# ------------------------------------------------------------------ cancelamento


def test_cancel_queued_batch(advertisers):
    batch = batches.create_batch()

    batch = batches.cancel_batch(batch)

    assert batch.status == Status.CANCELLED
    assert (batch.done, batch.cancelled) == (3, 3)
    assert batch.runs.filter(status=RunStatus.CANCELLED).count() == 3
    with pytest.raises(batches.BatchNotCancellable):
        batches.cancel_batch(batch)


def test_cancel_between_advertisers(advertisers, mocker):
    """O admin cancela enquanto o primeiro anunciante roda: ele termina, os outros não começam."""

    def effect(advertiser, batch, _c):
        _run_ok(batch, advertiser)
        batches.cancel_batch(XmlImportBatch.objects.get(pk=batch.pk))

    _fake_importer(mocker, effect)
    batch = batches.create_batch()

    summary = batches.run_batch(batch.pk, lock_wait=0)

    batch.refresh_from_db()
    assert batch.status == Status.CANCELLED
    assert (batch.done, batch.ok, batch.cancelled) == (3, 1, 2)
    assert summary["cancelados"] == 2
    assert batch.runs.filter(status=RunStatus.SUCCESS).count() == 1
    assert batch.runs.filter(status=RunStatus.CANCELLED).count() == 2


def test_cancel_inside_advertiser(advertisers, mocker):
    """O ponto de checagem dentro do anunciante levanta ``ImportCancelled``; o lote fecha sem gravar os demais."""

    def effect(advertiser, batch, cancel_check):
        batches.cancel_batch(XmlImportBatch.objects.get(pk=batch.pk))
        assert cancel_check() is True
        now = timezone.now()
        XmlImportRun.objects.create(
            advertiser=advertiser,
            batch=batch,
            status=RunStatus.CANCELLED,
            started_at=now,
            finished_at=now,
        )
        raise ImportCancelled("cancel_check")

    _fake_importer(mocker, effect)
    batch = batches.create_batch()

    batches.run_batch(batch.pk, lock_wait=0)

    batch.refresh_from_db()
    assert batch.status == Status.CANCELLED
    assert (batch.done, batch.ok, batch.cancelled) == (3, 0, 3)
    assert batch.heartbeat_at is not None


def test_cancel_check_renews_heartbeat(advertisers):
    batch = batches.create_batch()
    XmlImportBatch.objects.filter(pk=batch.pk).update(
        status=Status.RUNNING, heartbeat_at=timezone.now() - timedelta(hours=1)
    )
    cancel_check = batches._cancel_check(batch.pk)

    assert cancel_check() is False
    batch.refresh_from_db()
    assert batch.heartbeat_at > timezone.now() - timedelta(minutes=1)


def test_applier_stops_at_first_checkpoint(advertisers):
    with pytest.raises(ImportCancelled):
        Applier(advertisers[0]).run([{"codigo": "A1"}], cancel_check=lambda: True)


def test_abandoned_batch_fails(advertisers):
    batch = batches.create_batch()
    now = timezone.now()
    XmlImportRun.objects.create(
        advertiser=advertisers[0], batch=batch, status=RunStatus.RUNNING, started_at=now
    )
    XmlImportBatch.objects.filter(pk=batch.pk).update(
        status=Status.RUNNING, heartbeat_at=now - timedelta(hours=1)
    )

    assert batches.active_batch() is None

    batch.refresh_from_db()
    assert batch.status == Status.FAILED
    assert "sem batimento" in batch.error_message
    assert batch.runs.get(advertiser=advertisers[0]).status == RunStatus.FAILED
    assert batch.runs.filter(status=RunStatus.SKIPPED).count() == 2


def test_active_batch_keeps_heartbeating_one(advertisers):
    batch = batches.create_batch()
    XmlImportBatch.objects.filter(pk=batch.pk).update(
        status=Status.RUNNING, heartbeat_at=timezone.now()
    )
    assert batches.active_batch().pk == batch.pk


# ------------------------------------------------------------------ endpoints


BASE = "/api/v1/xml-import-runs/batches/"


def test_api_creates_batch_for_all(advertisers, admin_api, mocker):
    thread = mocker.patch("core.modules.xml_import_run.view.start_batch_in_background")

    r = admin_api.post(BASE, {}, format="json")

    assert r.status_code == 202, r.content
    data = r.json()["data"]
    assert data["scope"] == "ALL" and data["total_advertisers"] == 3 and data["status"] == "QUEUED"
    assert [p["name"] for p in data["pending"]] == ["Ana", "Bia", "Caio"]
    thread.assert_called_once()
    assert (
        XmlImportBatch.objects.get(pk=data["id"]).created_by_id == admin_api.handler._force_user.pk
    )


def test_api_creates_selected_batch(advertisers, admin_api, mocker):
    mocker.patch("core.modules.xml_import_run.view.start_batch_in_background")
    ana, _, caio = advertisers

    r = admin_api.post(BASE, {"advertisers": [str(caio.pk), str(ana.pk)]}, format="json")

    assert r.status_code == 202, r.content
    data = r.json()["data"]
    assert data["scope"] == "SELECTED"
    assert [p["name"] for p in data["pending"]] == ["Ana", "Caio"]


def test_api_rejects_without_xml_and_empty_list(advertisers, admin_api):
    assert (
        admin_api.post(BASE, {"advertisers": [str(uuid.uuid4())]}, format="json").status_code == 400
    )
    assert admin_api.post(BASE, {"advertisers": []}, format="json").status_code == 400


def test_api_409_when_advertiser_in_active_batch(advertisers, admin_api, mocker):
    mocker.patch("core.modules.xml_import_run.view.start_batch_in_background")
    ana = advertisers[0]
    assert admin_api.post(BASE, {"advertisers": [str(ana.pk)]}, format="json").status_code == 202

    r = admin_api.post(BASE, {}, format="json")

    assert r.status_code == 409
    assert "lote em andamento" in r.json()["message"]


def test_api_active_batch_and_cancel(advertisers, admin_api, mocker):
    mocker.patch("core.modules.xml_import_run.view.start_batch_in_background")
    created = admin_api.post(BASE, {}, format="json").json()["data"]

    active = admin_api.get(f"{BASE}active/")
    assert active.status_code == 200 and active.json()["data"]["id"] == created["id"]

    cancel = admin_api.post(f"{BASE}{created['id']}/cancel/")
    assert cancel.status_code == 200, cancel.content
    assert cancel.json()["data"]["status"] == "CANCELLED"
    assert cancel.json()["data"]["cancelled"] == 3

    assert admin_api.post(f"{BASE}{created['id']}/cancel/").status_code == 409
    assert admin_api.get(f"{BASE}active/").json()["data"] is None
    detail = admin_api.get(f"{BASE}{created['id']}/").json()["data"]
    assert len(detail["runs"]) == 3 and detail["pending"] == []
    assert admin_api.get(BASE).json()["data"]["results"][0]["id"] == created["id"]


def test_api_run_imports_as_single_batch(advertisers, admin_api, mocker):
    thread = mocker.patch("core.modules.xml_import_run.view.start_batch_in_background")
    ana = advertisers[0]

    r = admin_api.post(
        "/api/v1/xml-import-runs/run/",
        {"advertiser": str(ana.pk), "simulate": False},
        format="json",
    )

    assert r.status_code == 202, r.content
    batch = XmlImportBatch.objects.get(pk=r.json()["data"]["batch"])
    assert batch.scope == "SELECTED" and batch.advertiser_ids == [str(ana.pk)]
    thread.assert_called_once_with(batch.pk)


def test_api_runs_list_filters_by_batch(advertisers, admin_api):
    batch = batches.create_batch()
    _run_ok(batch, advertisers[0])
    _run_ok(None, advertisers[1])

    r = admin_api.get(f"/api/v1/xml-import-runs/?batch={batch.pk}")

    assert r.status_code == 200
    results = r.json()["data"]["results"]
    assert len(results) == 1 and results[0]["status"] == "SUCCESS"


def _finished_batch(advertisers, minutes_ago, status=Status.SUCCESS):
    """Lote concluído há ``minutes_ago`` minutos, com uma execução de 5 imóveis por anunciante."""
    batch = batches.create_batch(advertiser_ids=[a.pk for a in advertisers])
    created = timezone.now() - timedelta(minutes=minutes_ago)
    XmlImportBatch.objects.filter(pk=batch.pk).update(
        status=status, created_at=created, started_at=created, finished_at=created
    )
    for advertiser in advertisers:
        _run_ok(batch, advertiser)
    return batch


def test_api_batches_list_is_paginated_with_property_totals(advertisers, admin_api):
    old = _finished_batch(advertisers, 120)
    new = _finished_batch(advertisers[:2], 10)
    XmlImportRun.objects.filter(batch=new, advertiser=advertisers[0]).update(
        valid_properties=3, invalid_properties=2
    )

    r = admin_api.get(f"{BASE}?page_size=1")

    assert r.status_code == 200, r.content
    data = r.json()["data"]
    assert (data["count"], data["total_pages"], len(data["results"])) == (2, 2, 1)
    first = data["results"][0]
    assert first["id"] == str(new.pk)
    assert (
        first["total_properties"],
        first["valid_properties"],
        first["invalid_properties"],
    ) == (10, 8, 2)
    second = admin_api.get(f"{BASE}?page_size=1&page=2").json()["data"]["results"][0]
    assert second["id"] == str(old.pk) and second["total_properties"] == 15


def test_api_batches_list_filters(advertisers, admin_api):
    ana, bia, _ = advertisers
    only_ana = _finished_batch([ana], 30)
    failed = _finished_batch([bia], 20, status=Status.FAILED)

    def ids(query):
        return [b["id"] for b in admin_api.get(f"{BASE}?{query}").json()["data"]["results"]]

    assert ids(f"advertiser={ana.pk}") == [str(only_ana.pk)]
    assert ids("search=bi") == [str(failed.pk)]
    assert ids("status=FAILED") == [str(failed.pk)]
    assert ids("ordering=created_at") == [str(only_ana.pk), str(failed.pk)]
    # Filtrar por anunciante não muda a soma: o lote continua com todas as execuções.
    assert admin_api.get(f"{BASE}?search=ana").json()["data"]["results"][0]["total_properties"] == 5


def test_api_batch_detail_has_property_totals(advertisers, admin_api):
    batch = _finished_batch(advertisers, 5)

    detail = admin_api.get(f"{BASE}{batch.pk}/").json()["data"]

    assert detail["total_properties"] == 15 and len(detail["runs"]) == 3


def test_api_runs_without_batch(advertisers, admin_api):
    batch = _finished_batch([advertisers[0]], 5)
    _run_ok(None, advertisers[1])

    r = admin_api.get("/api/v1/xml-import-runs/?batch__isnull=true")

    results = r.json()["data"]["results"]
    assert [x["advertiser_name"] for x in results] == ["Bia"]
    run = XmlImportRun.objects.get(batch=batch)
    detail = admin_api.get(f"/api/v1/xml-import-runs/{run.pk}/").json()["data"]
    assert detail["batch"] == str(batch.pk) and detail["batch_started_at"]


def test_api_requires_permission(advertisers, user):
    client = APIClient()
    client.force_authenticate(user)
    assert client.post(BASE, {}, format="json").status_code == 403
