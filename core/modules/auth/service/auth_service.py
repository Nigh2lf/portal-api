from collections import defaultdict

from core.models import Permission

CRUD = ("create", "read", "update", "delete")


def build_permissions(user):
    """
    Monta o mapa das permissões CRUD concedidas ao usuário, uma entrada por ``view_name``.

    Só entram telas e ações concedidas: ausência significa sem permissão. O mapa vai no
    JWT, que o site grava em dois cookies (access e refresh); com as 34 telas e todas as
    ações em ``false`` cada token passava de 3 KB e a resposta do login/cadastro estourava
    o buffer de 4 KB do nginx (502).

    Args:
        user: usuário autenticado.

    Returns:
        {"<view_name>": {"<ação concedida>": True, ...}}
    """
    tree = defaultdict(dict)
    rows = Permission.objects.filter(
        menu__view__isnull=False, profiles__users=user, profiles__is_active=True
    ).values_list("menu__view", "type")
    for view, kind in rows.distinct():
        key = kind.lower()
        if key in CRUD:
            tree[view][key] = True

    return dict(tree)


def display_name(user):
    """
    Nome exibido no app.

    Args:
        user: usuário autenticado.

    Returns:
        str: o nome cadastrado ou o e-mail como fallback.
    """
    return user.name or user.email
