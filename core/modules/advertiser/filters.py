"""Situação da importação XML na listagem de anunciantes (``GET /advertisers/``).

O anunciante entra na importação do cron quando está publicado e tem integração ativa com
URL de XML (mesma regra de ``xml_import.services.execution.advertisers_with_xml``). A
situação vira uma anotação, para filtrar, ordenar e mostrar com uma única query.
"""

from django.db.models import Case, CharField, OuterRef, Q, Subquery, Value, When
from django_filters import rest_framework as filters

from core.models import Advertiser, XmlImportRun


class XmlImportStatus:
    """Situação do anunciante na importação XML."""

    ACTIVE = "ACTIVE"
    NOT_PUBLISHED = "NOT_PUBLISHED"
    INACTIVE = "INACTIVE"
    NO_XML = "NO_XML"

    choices = (
        (ACTIVE, "Importando"),
        (NOT_PUBLISHED, "XML ativo, anunciante não publicado"),
        (INACTIVE, "Integração desativada"),
        (NO_XML, "Sem XML"),
    )


def with_import_status(queryset):
    """
    Anota ``xml_import_status`` e o resultado da última execução de cada anunciante

    Returns:
        queryset com ``xml_import_status``, ``last_run_status`` e ``last_run_at`` (início
        da execução mais recente; ``None`` quando nunca importou)
    """
    has_xml = Q(integration__isnull=False) & ~Q(integration__xml_url="")
    last_run = XmlImportRun.objects.filter(advertiser=OuterRef("pk")).order_by("-started_at")
    return queryset.annotate(
        xml_import_status=Case(
            When(~has_xml, then=Value(XmlImportStatus.NO_XML)),
            When(integration__is_active=False, then=Value(XmlImportStatus.INACTIVE)),
            When(is_published=False, then=Value(XmlImportStatus.NOT_PUBLISHED)),
            default=Value(XmlImportStatus.ACTIVE),
            output_field=CharField(),
        ),
        last_run_status=Subquery(last_run.values("status")[:1]),
        last_run_at=Subquery(last_run.values("started_at")[:1]),
    )


class AdvertiserFilter(filters.FilterSet):
    """Filtros da listagem; ``xml_import_status`` e ``last_run_status`` usam a anotação."""

    xml_import_status = filters.ChoiceFilter(choices=XmlImportStatus.choices)
    last_run_status = filters.ChoiceFilter(
        choices=(*XmlImportRun.Status.choices, ("NONE", "Nunca importou")),
        method="filter_last_run_status",
    )

    class Meta:
        model = Advertiser
        fields = ["portal", "plan", "type", "is_published", "has_hotsite"]

    def filter_last_run_status(self, queryset, name, value):
        if value == "NONE":
            return queryset.filter(last_run_status__isnull=True)
        return queryset.filter(last_run_status=value)
