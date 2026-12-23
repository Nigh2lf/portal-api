from core.models import NO_MAIN_CITY_REGION, Dispatch
from core.services.property_requests import partner_candidates, partner_dispatches


def partner_groups(property_request) -> dict:
    """
    Anunciantes aptos a receber a encomenda, agrupados pela cidade do portal de cada um

    O grupo do portal da encomenda vem primeiro, depois os portais combinados a ele e,
    por fim, os demais em ordem alfabética. Cada anunciante traz o último envio desta
    encomenda para ele, se houver.

    Args:
        property_request: a encomenda

    Returns:
        dict com ``groups[]`` e ``sent_count`` (anunciantes que já receberam)
    """
    last = {}
    for dispatch in (
        partner_dispatches()
        .filter(source_id=property_request.pk, advertiser__isnull=False)
        .order_by("created_at")
        .only("advertiser_id", "status", "sent_at", "created_at")
    ):
        last[dispatch.advertiser_id] = dispatch

    request_portal = property_request.portal
    combined = set(request_portal.combined_portals.values_list("pk", flat=True))

    def rank(portal_id):
        if portal_id == request_portal.pk:
            return 0
        return 1 if portal_id in combined else 2

    groups = {}
    advertisers = partner_candidates().select_related("portal__main_city").order_by("name")
    for advertiser in advertisers:
        portal = advertiser.portal
        group = groups.get(portal.pk)
        if group is None:
            group = groups[portal.pk] = {
                "portal": str(portal.pk),
                "portal_name": portal.name,
                "city_name": portal.main_city.name if portal.main_city_id else NO_MAIN_CITY_REGION,
                "is_request_portal": rank(portal.pk) < 2,
                "advertisers": [],
                "_rank": rank(portal.pk),
            }
        dispatch = last.get(advertiser.pk)
        group["advertisers"].append(
            {
                "id": str(advertiser.pk),
                "name": advertiser.name,
                "email": advertiser.email,
                "type_label": advertiser.get_type_display(),
                "last_status": dispatch.status if dispatch else None,
                "last_dispatch_at": (dispatch.sent_at or dispatch.created_at).isoformat() if dispatch else None,
            }
        )

    ordered = sorted(groups.values(), key=lambda g: (g["_rank"], g["city_name"], g["portal_name"]))
    for group in ordered:
        del group["_rank"]
    sent_count = sum(1 for dispatch in last.values() if dispatch.status == Dispatch.Status.SENT)
    return {"groups": ordered, "sent_count": sent_count}
