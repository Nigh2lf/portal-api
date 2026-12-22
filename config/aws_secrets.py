"""
Variáveis de ambiente vindas do AWS Secrets Manager.

Com ``AWS_SECRETS_MANAGER_SECRET_ID`` definido (no ``.env`` ou no ambiente), o
``settings.py`` busca esse secret antes de ler qualquer configuração. O secret é um JSON
plano ``{"NOME": "valor"}`` (modelo em ``secrets_template.json``).

Ordem de prioridade: variável do ambiente > ``.env`` > secret. O secret só preenche o
que ainda não está definido ou está vazio (``AWS_ACCESS_KEY_ID=`` em branco no ``.env``
recebe o valor do secret); valor vazio no secret é ignorado, para valer o padrão do
``settings.py`` (``int("")`` derrubaria a API).

Credenciais da AWS pela cadeia padrão do boto3: no EC2, o papel IAM da instância; em
outro lugar, ``AWS_PROFILE`` ou ``AWS_ACCESS_KEY_ID``/``AWS_SECRET_ACCESS_KEY`` no
``.env``. Falha ao buscar derruba a inicialização com a causa, em vez de subir a API
sem configuração.
"""

from __future__ import annotations

import json
import os


def load_aws_secrets() -> int:
    """
    Copia para ``os.environ`` as chaves do secret que ainda não estão definidas

    Returns:
        Quantas variáveis foram definidas a partir do secret (0 sem secret configurado)
    """
    secret_id = os.getenv("AWS_SECRETS_MANAGER_SECRET_ID", "").strip()
    if not secret_id:
        return 0

    import boto3
    from botocore.exceptions import BotoCoreError, ClientError

    region = (
        os.getenv("AWS_SECRETS_MANAGER_REGION", "").strip()
        or os.getenv("AWS_DEFAULT_REGION", "").strip()
        or "us-east-1"
    )
    try:
        client = boto3.session.Session().client("secretsmanager", region_name=region)
        raw = client.get_secret_value(SecretId=secret_id)["SecretString"]
        values = json.loads(raw)
    except (BotoCoreError, ClientError, KeyError, ValueError) as exc:
        raise RuntimeError(
            f"Não foi possível ler o secret '{secret_id}' ({region}) do AWS Secrets Manager: {exc}"
        ) from exc
    if not isinstance(values, dict):
        raise RuntimeError(f"O secret '{secret_id}' precisa ser um JSON de chave e valor.")

    loaded = 0
    for name, value in values.items():
        if value is None or str(value) == "" or os.environ.get(name):
            continue
        os.environ[name] = str(value)
        loaded += 1
    return loaded
