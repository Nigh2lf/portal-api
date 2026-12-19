from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, ValidationError
from rest_framework.permissions import IsAuthenticated

from core.classes.base_viewset import BaseModelViewSet
from core.classes.exception_handler import envelope_success
from core.classes.permission import CustomPermissionClass
from core.models import RejectedFeature
from core.modules.rejected_feature.serializer import (
    RejectedFeatureLinkSerializer,
    RejectedFeatureSerializer,
)
from core.services.public_cache import invalidation_batch
from xml_import.services.features import link_rejected_feature, sync_rejected_features


class RejectedFeatureViewSet(BaseModelViewSet):
    """Nomes de característica dos feeds XML que o catálogo não reconhece (aba do admin)."""

    # Mesma tela e mesma permissão do catálogo: quem vê Características opera as rejeitadas.
    view_name = "feature"
    view_read = True
    router_user = ["ADMIN"]
    # Só leitura e as duas actions: a lista é um resumo calculado, não um cadastro.
    http_method_names = ["get", "post", "head", "options"]
    permission_classes = [IsAuthenticated, CustomPermissionClass]
    serializer_class = RejectedFeatureSerializer
    search_fields = ["name"]
    filterset_fields = ["scope"]
    ordering_fields = ["properties_count", "name", "last_seen_at", "created_at"]
    ordering = ("-properties_count", "name")

    def get_queryset(self):
        return RejectedFeature.objects.all()

    def list(self, request, *args, **kwargs):
        """
        Lista os nomes rejeitados, do mais usado para o menos

        Returns:
            envelope paginado com `[{id, scope, name, properties_count, last_seen_at, created_at}]`
        """
        return super().list(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        raise MethodNotAllowed("POST")

    @action(detail=True, methods=["post"], url_path="link")
    def link(self, request, pk=None):
        """
        Aceita o nome rejeitado como sinônimo de uma característica do catálogo

        Returns:
            envelope com `{feature, feature_name, alias, properties_linked}`
        """
        rejected = self.get_object()
        serializer = RejectedFeatureLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        feature = serializer.validated_data["feature"]
        alias = rejected.name
        try:
            # A troca nos imóveis é em lote (sem sinais): o cache público é limpo ao sair.
            with invalidation_batch(user=str(request.user), everything=True):
                moved = link_rejected_feature(rejected, feature)
        except ValueError as exc:
            raise ValidationError({"feature": [str(exc)]}) from exc
        return envelope_success(
            data={
                "feature": str(feature.pk),
                "feature_name": feature.name,
                "alias": alias,
                "properties_linked": moved,
            },
            message="Característica vinculada.",
        )

    @action(detail=False, methods=["post"], url_path="refresh")
    def refresh(self, request):
        """
        Refaz a lista a partir do texto livre dos imóveis (a importação já faz isso no fim)

        Returns:
            envelope com `{total}`
        """
        return envelope_success(
            data={"total": sync_rejected_features()}, message="Lista atualizada."
        )
