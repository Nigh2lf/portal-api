class SoftDeletedScopeMixin:
    """Listagem só dos ativos (``?deleted=true`` mostra os excluídos); o detalhe abre qualquer um."""

    def scope_deleted(self, queryset):
        """
        Aplica o recorte de exclusão lógica conforme a action

        Args:
            queryset: queryset de um model com ``SoftDeleteMixin``

        Returns:
            queryset filtrado
        """
        if self.action == "retrieve":
            return queryset
        if self.action == "list" and self.request.query_params.get("deleted") == "true":
            return queryset.dead()
        return queryset.alive()
