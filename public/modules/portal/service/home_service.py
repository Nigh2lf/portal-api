from datetime import timedelta

from django.db.models import Case, CharField, Count, Q, Value, When
from django.utils import timezone

from core.models import (
    Ad,
    Banner,
    City,
    Feature,
    Neighborhood,
    Portal,
    Property,
    PropertyType,
    SearchLog,
)
from public.services.scope import portal_ids, visible_properties, with_card_data

PURPOSE_CASE = Case(
    When(sale_price__isnull=False, then=Value("SALE")),
    When(rent_price__isnull=False, then=Value("RENT")),
    default=Value("SEASONAL"),
    output_field=CharField(),
)


class HomeService:
    def __init__(self, portal: Portal):
        self.portal = portal

    def scope(self):
        """Imóveis visíveis no portal: publicados, de anunciantes ativos no portal (ou combinados) e nas cidades cobertas."""
        return visible_properties(self.portal)

    def cards_queryset(self, queryset):
        return with_card_data(queryset)

    def featured(self, limit=12):
        """Destaques do portal; completa com os mais recentes quando há menos que o limite."""
        featured_items = list(
            self.cards_queryset(self.scope().exclude(ad_type=Property.AdType.NORMAL))
            .annotate(ad_rank=Property.ad_rank_expression())
            .order_by("-ad_rank", "-updated_at")[:limit]
        )
        if len(featured_items) < limit:
            ids = [p.pk for p in featured_items]
            extra = self.cards_queryset(self.scope().exclude(pk__in=ids)).order_by("-updated_at")[: limit - len(featured_items)]
            featured_items.extend(extra)
        return featured_items

    def total_properties(self):
        return self.scope().count()

    def top_searches(self, limit=15, days=90):
        """Combinações mais buscadas (SearchLog); sem registros, usa as combinações com mais anúncios.

        Portal combinado (Serra) soma as buscas dos portais que agrega, como já faz com os imóveis:
        com só as próprias, um domínio novo mostraria uma ou duas combinações por meses.
        """
        since = timezone.now() - timedelta(days=days)
        logs = (
            SearchLog.objects.filter(
                portal_id__in=portal_ids(self.portal), created_at__gte=since, property_type__isnull=False, neighborhood__isnull=False
            )
            .values(
                "purpose",
                "property_type__name",
                "property_type__slug",
                "city__name",
                "city__slug",
                "city__state__code",
                "neighborhood__name",
                "neighborhood__slug",
            )
            .annotate(total=Count("id"))
            .order_by("-total")[:limit]
        )
        rows = list(logs)
        if not rows:
            rows = list(
                self.scope()
                .exclude(neighborhood=None)
                .annotate(purpose=PURPOSE_CASE)
                .values(
                    "purpose",
                    "property_type__name",
                    "property_type__slug",
                    "city__name",
                    "city__slug",
                    "city__state__code",
                    "neighborhood__name",
                    "neighborhood__slug",
                )
                .annotate(total=Count("id"))
                .order_by("-total")[:limit]
            )
        return [
            {
                "purpose": r["purpose"],
                "property_type": {"name": r["property_type__name"], "slug": r["property_type__slug"]},
                "city": {"name": r["city__name"], "slug": r["city__slug"], "state_code": r["city__state__code"]},
                "neighborhood": {"name": r["neighborhood__name"], "slug": r["neighborhood__slug"]},
                "total": r["total"],
            }
            for r in rows
        ]

    def top_neighborhoods(self, limit=15):
        rows = (
            self.scope()
            .exclude(neighborhood=None)
            .values("neighborhood_id", "neighborhood__name", "neighborhood__slug", "city__name", "city__slug", "city__state__code")
            .annotate(total=Count("id"))
            .order_by("-total", "neighborhood__name")[:limit]
        )
        return [
            {
                "neighborhood": {"id": r["neighborhood_id"], "name": r["neighborhood__name"], "slug": r["neighborhood__slug"]},
                "city": {"name": r["city__name"], "slug": r["city__slug"], "state_code": r["city__state__code"]},
                "total": r["total"],
            }
            for r in rows
        ]

    def banners(self):
        return Banner.objects.filter(is_active=True).filter(Q(portal=self.portal) | Q(portal__isnull=True)).order_by("-created_at")

    def ads(self, page=None, kind=None):
        now = timezone.now()
        qs = Ad.objects.filter(portal=self.portal, is_active=True, starts_at__lte=now, ends_at__gte=now).select_related("placement")
        if page:
            qs = qs.filter(placement__page=page)
        if kind:
            qs = qs.filter(placement__kind=kind)
        return qs.order_by("-created_at")

    def catalog(self):
        """Opções do formulário de busca: tipos, cidades do portal e bairros com anúncios."""
        city_ids = list(self.portal.portal_cities.order_by("sort_order").values_list("city_id", flat=True))
        count = dict(
            self.scope().exclude(neighborhood=None).values_list("neighborhood_id").annotate(total=Count("id")).values_list("neighborhood_id", "total")
        )
        neighborhoods = Neighborhood.objects.filter(pk__in=count.keys(), is_active=True).select_related("city").order_by("name")
        return {
            "property_types": PropertyType.objects.filter(is_active=True).order_by("sort_order", "name"),
            "cities": City.objects.filter(pk__in=city_ids, is_active=True).select_related("state").order_by("name"),
            "neighborhoods": [(b, count.get(b.pk, 0)) for b in neighborhoods],
            "features": Feature.objects.filter(is_active=True).order_by("scope", "sort_order", "name"),
        }
