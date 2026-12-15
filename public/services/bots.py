"""Robôs (buscadores, raspadores, prévias de link) nas estatísticas do site.

Robô não é visita: contar um deles infla o número que o anunciante vê e enche as tabelas de
estatística. O site **continua respondendo normalmente** a eles — barrar o Googlebot tiraria
os imóveis das buscas; o que muda é só o que a API grava.

A identificação é pelo ``User-Agent`` do visitante, que o site repassa em
``X-Visitor-User-Agent`` (``core/middleware/visitor_ip.py``). User agent vazio conta como
visita de propósito: se esse repasse quebrar de novo, o número fica estranho e aparece, em vez
de zerar calado.
"""

import re

# Nomes que aparecem no User-Agent de robôs conhecidos.
KNOWN_BOTS = (
    # Prévia de link em redes e mensageiros
    "facebookexternalhit",
    "whatsapp",
    "telegrambot",
    "discordbot",
    "slackbot",
    "skypeuripreview",
    "embedly",
    "quora link preview",
    "pinterest",
    "vkshare",
    # Buscadores
    "baiduspider",
    "yandex",
    "sogou",
    "exabot",
    "duckduckbot",
    "petalbot",
    "applebot",
    "amazonbot",
    "bytespider",
    "yeti",
    "ia_archiver",
    "archive.org",
    # SEO e raspagem comercial
    "semrush",
    "ahrefs",
    "mj12",
    "dotbot",
    "dataforseo",
    "serpstat",
    "screaming frog",
    # Coletores de IA
    "gptbot",
    "chatgpt",
    "oai-searchbot",
    "ccbot",
    "claudebot",
    "claude-web",
    "anthropic",
    "perplexity",
    "elevenlabs",
    "meta-externalagent",
    # Bibliotecas e navegadores automatizados
    "python-requests",
    "python-urllib",
    "scrapy",
    "curl/",
    "wget",
    "go-http-client",
    "java/",
    "okhttp",
    "axios",
    "node-fetch",
    "libwww",
    "apache-httpclient",
    "headlesschrome",
    "phantomjs",
    "puppeteer",
    "playwright",
    "lighthouse",
    # Monitoramento
    "pingdom",
    "statuscake",
    "uptimerobot",
    "site24x7",
)

# Pega os que não estão na lista (``Googlebot/2.1``, ``SeuBot/1.0``). O caractere depois
# evita casar com modelo de aparelho: ``CUBOT_X30`` é um celular, não um robô.
GENERIC_BOT = re.compile(r"(?:bot|spider|crawler|crawling)(?:[^a-z0-9]|$)")

# Modelos de aparelho que a regra genérica pegaria pelo nome.
DEVICE_NAMES = ("cubot",)


def is_bot(request) -> bool:
    """
    Diz se a requisição é de robô, pelo User-Agent do visitante

    Args:
        request: requisição com o ``User-Agent`` já trocado pelo do visitante

    Returns:
        ``True`` para robô conhecido ou com "bot"/"spider"/"crawler" no nome
    """
    user_agent = (request.META.get("HTTP_USER_AGENT") or "").lower()
    if not user_agent:
        return False
    if any(name in user_agent for name in KNOWN_BOTS):
        return True
    for device in DEVICE_NAMES:
        user_agent = user_agent.replace(device, "")
    return bool(GENERIC_BOT.search(user_agent))
