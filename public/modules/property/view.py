from django.db.models import Q
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle

from core.classes.base_viewset import BaseViewSet
from core.classes.exception_handler import envelope_success
from core.models import (
    Advertiser,
    Property,
    PropertyContactClick,
    PropertyPhoto,
)
from core.services.deferred_writes import defer
from core.services.public_cache import cached
from public.modules.portal.serializer import PublicPropertyCardSerializer
from public.modules.property.serializer import (
    PublicContactClickSerializer,
    PublicInquirySerializer,
    PublicPhotoSerializer,
    PublicPropertyDetailSerializer,
    PublicSearchResultSerializer,
)
from public.modules.property.service import PURPOSE_PRICE_FIELD, SearchFilters, SearchService
from public.modules.property.service.inquiry_service import InquiryService
from public.modules.property.service.view_service import record_view
from public.services.bots import is_bot
from public.services.scope import (
    attach_advertiser_totals,
    cached_portal,
    visible_properties,
    with_card_data,
)
from public.services.sender import client_ip, is_mobile

MAX_IDS = 100


class PublicPropertyViewSet(BaseViewSet):
    # allow-any: busca e detalhe do site público; sem login, throttle por IP.
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"
    lookup_field = "slug"
    # O slugify mantém "_", e os códigos do XML trazem (ex.: ...-idi1682_1-2941019).
    lookup_value_regex = r"[a-z0-9_-]+"

    def get_portal(self):
        portal = cached_portal(self.kwargs.get("portal_slug"))
        if portal is None:
            raise NotFound("Portal não encontrado.")
        return portal

    def list(self, request, portal_slug=None):
        """
        Busca de imóveis do portal com filtros, abas por objetivo e paginação

        Returns:
            envelope com `{results, count, page, page_size, total_pages, counters, max_price, applied}`
        """
        portal = self.get_portal()
        filters = SearchFilters.from_query(request.query_params, default_page_size=portal.results_per_page or 30)
        service = SearchService(portal)
        params = {k: request.query_params.getlist(k) for k in sorted(request.query_params) if k != "track"}

        def build():
            result = service.search(filters)
            return {"data": PublicSearchResultSerializer(result, context={"request": request}).data, "applied": result["applied"]}

        r = cached("listing", build, portal=portal.slug, params={"view": "search", **params})
        if request.query_params.get("track", "1") != "0":
            service.log(filters, r["applied"], request)
        return envelope_success(data=r["data"])

    def retrieve(self, request, portal_slug=None, slug=None):
        """
        Detalhe do imóvel (por slug ou código) com anunciante, relacionados e links (`?related=0` omite os relacionados)

        Returns:
            envelope com `{property, related, related_links}`; 404 se não visível no portal
        """
        portal = self.get_portal()
        key = (slug or "").lower()
        with_related = request.query_params.get("related", "1") != "0"
        r = cached(
            "listing",
            lambda: self._detail_payload(portal, slug, with_related),
            portal=portal.slug,
            item=key,
            params={"view": "detail", "related": with_related},
        )
        if request.query_params.get("track", "1") != "0" and not is_bot(request):
            # record_view aplica a trava: mesmo IP não reconta o imóvel dentro da janela (F5).
            defer(
                record_view,
                property_id=r["track"]["property_id"],
                reference_code=r["track"]["reference_code"],
                advertiser_id=r["track"]["advertiser_id"],
                portal=portal,
                ip_address=client_ip(request),
                referer=(request.META.get("HTTP_REFERER") or "")[:2000],
                is_mobile=is_mobile(request),
            )
        return envelope_success(data=r["data"])

    def _visible_property(self, portal, slug, queryset=None):
        qs = queryset if queryset is not None else visible_properties(portal)
        prop = qs.filter(Q(slug=slug) | Q(reference_code__iexact=slug)).first()
        if prop is None:
            raise NotFound("Imóvel não encontrado.")
        return prop

    def _detail_payload(self, portal, slug, with_related=True):
        """
        Monta o detalhe do imóvel e os dados mínimos para registrar a visualização

        Args:
            portal: portal da requisição
            slug: slug ou código do imóvel
            com_relacionados: calcula os imóveis relacionados (o site busca à parte)

        Returns:
            ``{"data": {property, related, related_links}, "track": {property_id, reference_code, advertiser_id}}``
        """
        qs = with_card_data(visible_properties(portal), all_photos=True).select_related("advertiser", "advertiser__portal").prefetch_related("fees")
        prop = self._visible_property(portal, slug, qs)
        attach_advertiser_totals(portal, [prop.advertiser])
        related = SearchService(portal).related(prop) if with_related else []
        ctx = {"request": self.request}
        return {
            "data": {
                "property": PublicPropertyDetailSerializer(prop, context=ctx).data,
                "related": PublicPropertyCardSerializer(related, many=True, context=ctx).data,
                "related_links": self._related_links(prop),
            },
            "track": {"property_id": prop.pk, "reference_code": prop.reference_code, "advertiser_id": prop.advertiser_id},
        }

    @action(detail=True, methods=["get"], url_path="related")
    def related(self, request, portal_slug=None, slug=None):
        """
        Imóveis relacionados ao informado (mesmo tipo e cidade, preço mais próximo)

        Returns:
            envelope com até 6 cards; 404 se o imóvel não estiver visível no portal
        """
        portal = self.get_portal()

        def build():
            prop = self._visible_property(portal, slug)
            items = SearchService(portal).related(prop)
            return PublicPropertyCardSerializer(items, many=True, context={"request": request}).data

        data = cached("listing", build, portal=portal.slug, item=(slug or "").lower(), params={"view": "related"})
        return envelope_success(data=data)

    @action(detail=True, methods=["get"], url_path="photos")
    def photos(self, request, portal_slug=None, slug=None):
        """
        Fotos do imóvel, capa primeiro, para passar as fotos no card da listagem

        A listagem só traz a capa (carregar a galeria de todos os cards pesava na busca);
        o site chama este endpoint quando o visitante pede a próxima foto de um card.

        Returns:
            envelope com `[{id, url, thumbnail_url, sort_order, is_cover}]`; 404 se o imóvel
            não estiver visível no portal
        """
        portal = self.get_portal()

        def build():
            prop = self._visible_property(portal, slug, visible_properties(portal).only("pk"))
            photos = PropertyPhoto.objects.filter(property=prop).order_by(
                "-is_cover", "sort_order", "created_at"
            )
            return PublicPhotoSerializer(photos, many=True, context={"request": request}).data

        data = cached(
            "listing", build, portal=portal.slug, item=(slug or "").lower(), params={"view": "photos"}
        )
        return envelope_success(data=data)

    @action(detail=False, methods=["get"], url_path="by-ids")
    def by_ids(self, request, portal_slug=None):
        """
        Cards dos imóveis informados em `?ids=a,b,c` (favoritos do visitante)

        Returns:
            envelope com cards, só dos imóveis visíveis no portal
        """
        portal = self.get_portal()
        ids = [i.strip() for i in (request.query_params.get("ids") or "").split(",") if i.strip()][:MAX_IDS]
        if not ids:
            return envelope_success(data=[])

        def build():
            by_id = {str(p.pk): p for p in with_card_data(visible_properties(portal).filter(pk__in=ids))}
            ordered = [by_id[i] for i in ids if i in by_id]
            return PublicPropertyCardSerializer(ordered, many=True, context={"request": request}).data

        return envelope_success(data=cached("listing", build, portal=portal.slug, params={"view": "by-ids", "ids": ids}))

    @action(detail=False, methods=["post"], url_path="inquiries")
    def inquiries(self, request, portal_slug=None):
        """
        Mensagem do visitante ao anunciante de um imóvel ("Fale com o anunciante")

        Returns:
            envelope com `{id}`; 403 se o remetente estiver bloqueado
        """
        portal = self.get_portal()
        serializer = PublicInquirySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        inquiry = InquiryService(portal, client_ip(request)).create(
            serializer.validated_data,
            referer=request.META.get("HTTP_REFERER") or "",
            is_mobile=is_mobile(request),
        )
        return envelope_success(data={"id": inquiry.pk}, http_status=201)

    @action(detail=False, methods=["post"], url_path="contact-clicks")
    def contact_clicks(self, request, portal_slug=None):
        """
        Registra clique em "ver telefone" ou WhatsApp (estatística do anunciante)

        Returns:
            envelope com `{ok: true}`
        """
        portal = self.get_portal()
        serializer = PublicContactClickSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        prop = Property.objects.filter(pk=data["property"]).select_related("advertiser").first() if data.get("property") else None
        advertiser = prop.advertiser if prop else Advertiser.objects.filter(pk=data.get("advertiser")).first()
        if advertiser is None:
            raise ValidationError({"advertiser": ["Anunciante não encontrado."]})
        if is_bot(request):
            return envelope_success(data={"ok": True})
        PropertyContactClick.objects.create(
            property=prop,
            property_reference_code=prop.reference_code if prop else "",
            advertiser=advertiser,
            portal=portal,
            channel=data["channel"],
            ip_address=client_ip(request),
            is_mobile=is_mobile(request),
        )
        return envelope_success(data={"ok": True})

    @staticmethod
    def _related_links(prop):
        """Combinações objetivo + tipo + bairro/cidade para links de SEO no detalhe."""
        links = []
        neighborhood = prop.neighborhood
        for purpose in PURPOSE_PRICE_FIELD:
            if neighborhood:
                links.append({"purpose": purpose, "property_type": {"name": prop.property_type.name, "slug": prop.property_type.slug}, "city": {"name": prop.city.name, "slug": prop.city.slug, "state_code": prop.city.state.code}, "neighborhood": {"name": neighborhood.name, "slug": neighborhood.slug}})
            links.append({"purpose": purpose, "property_type": {"name": prop.property_type.name, "slug": prop.property_type.slug}, "city": {"name": prop.city.name, "slug": prop.city.slug, "state_code": prop.city.state.code}, "neighborhood": None})
        return links
