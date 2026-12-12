"""Tarefas curtas fora do caminho da resposta (e-mail, CRM), disparadas depois do commit.

O visitante não espera o provedor de e-mail nem o CRM do anunciante: a tarefa entra
numa fila de threads do próprio processo assim que a transação confirma. Se o
processo cair antes, a tarefa se perde; o registro do lead continua no banco e
aparece no admin e no painel do anunciante.

Com ``BACKGROUND_TASKS_ENABLED=False`` (testes) a tarefa roda na hora, na mesma thread.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections, transaction

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="background-tasks")


def _run(fn, args, kwargs, in_worker):
    # Só a thread de fundo recicla a própria conexão; inline, fechar quebraria a transação da requisição.
    if in_worker:
        close_old_connections()
    try:
        fn(*args, **kwargs)
    except Exception:  # noqa: BLE001 - tarefa de fundo nunca derruba nada
        logger.exception("background_tasks: falha em %s", getattr(fn, "__name__", fn))
    finally:
        if in_worker:
            close_old_connections()


def run_after_commit(fn, *args, **kwargs):
    """
    Agenda ``fn(*args, **kwargs)`` para depois do commit da transação atual

    Args:
        fn: função a executar (ex.: envio de e-mail)
        args: argumentos posicionais
        kwargs: argumentos nomeados
    """
    if not getattr(settings, "BACKGROUND_TASKS_ENABLED", True):
        transaction.on_commit(lambda: _run(fn, args, kwargs, in_worker=False))
        return
    transaction.on_commit(lambda: _executor.submit(_run, fn, args, kwargs, True))
