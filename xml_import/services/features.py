"""Características do feed XML → catálogo do site (``Feature``).

O catálogo é curado no admin: a importação **não cria** característica. Nome do feed que casa
com o catálogo (pelo nome ou pelos ``import_aliases``, sem acento e sem maiúsculas) vira vínculo;
o que não casa fica como texto no próprio imóvel (``Property.extra_features`` e
``Property.extra_condominium_features``) e entra na lista de rejeitadas (``RejectedFeature``),
onde o admin vincula o nome a uma característica real. Decisão D19 do ARQUITETURA.md.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict

from django.db import transaction
from django.utils import timezone

from core.models import Feature, Property, RejectedFeature
from xml_import.formats.base import normalize_name
from xml_import.services.resolver import _keys

logger = logging.getLogger(__name__)

# Teto de nomes de texto livre por imóvel e por escopo (feeds chegam a mandar centenas).
MAX_EXTRA_NAMES = 60
NAME_MAX_LENGTH = 100
# Campo de texto livre do imóvel para cada escopo.
EXTRA_FIELDS = {
    Feature.Scope.PROPERTY: "extra_features",
    Feature.Scope.CONDOMINIUM: "extra_condominium_features",
}
CHUNK = 500


class FeatureCatalog:
    """Catálogo ativo indexado por escopo + nome normalizado (nome e sinônimos)."""

    def __init__(self, features=None):
        if features is None:
            features = Feature.objects.filter(is_active=True).order_by("sort_order", "created_at")
        self.index = {}
        for f in features:
            for key in _keys(f.name, f.import_aliases):
                self.index.setdefault((f.scope, key), f)

    def match(self, scope, name):
        """A ``Feature`` que responde por esse nome do feed, ou ``None``."""
        return self.index.get((scope, normalize_name(name)))

    def split(self, scope, names):
        """
        Separa os nomes do feed entre catálogo e texto livre

        Args:
            scope: ``Feature.Scope``
            names: nomes como vieram do feed

        Returns:
            (ids das ``Feature`` casadas, nomes sem par), os dois sem repetidos e na ordem do feed
        """
        ids, extras, seen = [], [], set()
        for raw in names or []:
            name = str(raw or "").strip()[:NAME_MAX_LENGTH]
            key = normalize_name(name)
            if not key or key in seen:
                continue
            seen.add(key)
            feature = self.index.get((scope, key))
            if feature is not None:
                if feature.pk not in ids:
                    ids.append(feature.pk)
            elif len(extras) < MAX_EXTRA_NAMES:
                extras.append(name)
        return ids, extras


def sync_rejected_features():
    """
    Recalcula ``RejectedFeature`` a partir do texto livre dos imóveis não excluídos

    Uma passada só pelos imóveis que têm texto livre. Nome que deixou de aparecer sai da
    lista; nome novo entra; a contagem de imóveis é atualizada.

    Returns:
        quantidade de nomes rejeitados depois do recálculo
    """
    counts, spellings = Counter(), defaultdict(Counter)
    rows = (
        Property.objects.filter(deleted_at__isnull=True)
        .exclude(extra_features=[], extra_condominium_features=[])
        .values_list("extra_features", "extra_condominium_features")
    )
    for by_scope in rows.iterator(chunk_size=2000):
        for scope, names in zip(EXTRA_FIELDS, by_scope, strict=True):
            for name in names or []:
                key = normalize_name(name)[:NAME_MAX_LENGTH]
                if key:
                    counts[(scope, key)] += 1
                    spellings[(scope, key)][str(name)[:NAME_MAX_LENGTH]] += 1

    # Grafia exibida: a mais usada; no empate, a primeira em ordem alfabética (maiúscula
    # antes). Não depende da ordem em que o banco devolve os imóveis.
    display = {
        pair: min(by_name.items(), key=lambda item: (-item[1], item[0]))[0]
        for pair, by_name in spellings.items()
    }

    now = timezone.now()
    current = {(r.scope, r.key): r for r in RejectedFeature.objects.all()}
    to_create, to_update = [], []
    for pair, total in counts.items():
        row = current.get(pair)
        if row is None:
            to_create.append(
                RejectedFeature(
                    scope=pair[0],
                    key=pair[1],
                    name=display[pair],
                    properties_count=total,
                    last_seen_at=now,
                )
            )
        else:
            row.properties_count = total
            row.last_seen_at = now
            row.updated_at = now
            to_update.append(row)
    gone = [r.pk for pair, r in current.items() if pair not in counts]
    with transaction.atomic():
        if gone:
            RejectedFeature.objects.filter(pk__in=gone).delete()
        RejectedFeature.objects.bulk_create(to_create, batch_size=CHUNK, ignore_conflicts=True)
        RejectedFeature.objects.bulk_update(
            to_update, ["properties_count", "last_seen_at", "updated_at"], batch_size=CHUNK
        )
    return len(counts)


def sync_rejected_features_safely():
    """``sync_rejected_features`` para o fim da importação: a lista do admin nunca derruba a carga."""
    try:
        return sync_rejected_features()
    except Exception:  # noqa: BLE001 - resumo do admin; a importação já foi gravada
        logger.exception("xml_import: falha ao recalcular as características rejeitadas")
        return None


def move_text_to_feature(scope, keys, feature):
    """
    Troca o texto livre pelo vínculo com a característica, em todos os imóveis que têm o nome

    Args:
        scope: ``Feature.Scope`` (define qual campo de texto é varrido)
        keys: nomes normalizados que passam a valer como ``feature``
        feature: característica do catálogo que recebe os imóveis

    Returns:
        quantidade de imóveis alterados
    """
    field = EXTRA_FIELDS[scope]
    keys = set(keys)
    through = Property.features.through
    changed, links = [], []
    # ``Property.objects`` inclui os excluídos: o texto deles também é trocado, para o imóvel
    # voltar certo se for restaurado.
    for prop in Property.objects.exclude(**{field: []}).only("pk", field).iterator(chunk_size=2000):
        names = getattr(prop, field) or []
        kept = [n for n in names if normalize_name(n) not in keys]
        if len(kept) != len(names):
            setattr(prop, field, kept)
            changed.append(prop)
            links.append(through(property_id=prop.pk, feature_id=feature.pk))
    with transaction.atomic():
        Property.objects.bulk_update(changed, [field], batch_size=CHUNK)
        through.objects.bulk_create(links, batch_size=1000, ignore_conflicts=True)
    return len(changed)


def clean_aliases(name, aliases):
    """Sinônimos sem vazios, sem repetidos e sem o próprio nome da característica."""
    seen, out = {normalize_name(name)}, []
    for alias in aliases or []:
        text = str(alias or "").strip()[:NAME_MAX_LENGTH]
        key = normalize_name(text)
        if key and key not in seen:
            seen.add(key)
            out.append(text)
    return out


def alias_conflict(scope, names, exclude_pk=None):
    """
    Procura outra característica do mesmo escopo que já responde por um desses nomes

    Args:
        scope: ``Feature.Scope``
        names: nome e sinônimos que se quer gravar
        exclude_pk: a própria característica, na edição

    Returns:
        (nome em conflito, ``Feature`` dona dele) ou ``None``
    """
    wanted = {normalize_name(n): n for n in names if normalize_name(n)}
    others = Feature.objects.filter(scope=scope)
    if exclude_pk:
        others = others.exclude(pk=exclude_pk)
    for other in others:
        for key in _keys(other.name, other.import_aliases):
            if key in wanted:
                return wanted[key], other
    return None


def link_rejected_feature(rejected, feature):
    """
    Aceita um nome rejeitado como sinônimo de uma característica do catálogo

    Grava o nome em ``feature.import_aliases`` (a próxima importação já vincula), troca o
    texto livre pelo vínculo nos imóveis que têm esse nome hoje e tira o nome da lista de
    rejeitadas.

    Args:
        rejected: ``RejectedFeature`` escolhida no admin
        feature: ``Feature`` do mesmo escopo que passa a responder pelo nome

    Returns:
        quantidade de imóveis que ganharam o vínculo

    Raises:
        ValueError: escopos diferentes, ou o nome já é de outra característica
    """
    if rejected.scope != feature.scope:
        raise ValueError(
            "A característica rejeitada e a escolhida são de escopos diferentes (imóvel e condomínio)."
        )
    conflict = alias_conflict(feature.scope, [rejected.name], exclude_pk=feature.pk)
    if conflict:
        raise ValueError(f'"{rejected.name}" já é aceito como "{conflict[1].name}".')
    with transaction.atomic():
        aliases = clean_aliases(feature.name, [*(feature.import_aliases or []), rejected.name])
        if aliases != (feature.import_aliases or []):
            feature.import_aliases = aliases
            feature.save(update_fields=["import_aliases", "updated_at"])
        moved = move_text_to_feature(rejected.scope, {rejected.key}, feature)
        rejected.delete()
    return moved
