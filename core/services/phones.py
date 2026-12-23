"""Telefones: o banco guarda só dígitos (DDD + número, sem o 55); a formatação é na exibição."""

from __future__ import annotations

import re

# 0800, 0300, 0500 e 0900 começam com zero de verdade; nos demais o zero é prefixo de operadora/DDD antigo.
_NATIONAL_SERVICE = re.compile(r"^0[3589]00")


def normalize_phone(value: str | None) -> str:
    """
    Só os dígitos do telefone, sem o código do país e sem zero à esquerda

    "(24) 99999-9116", "+55 24 99999-9116" e "024 99999-9116" → "24999999116".
    Número estrangeiro ou incompleto volta só com os dígitos, sem outra mudança.
    """
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("0") and not _NATIONAL_SERVICE.match(digits):
        digits = digits.lstrip("0")
    if len(digits) in (12, 13) and digits.startswith("55"):
        digits = digits[2:]
    return digits


def is_valid_phone(digits: str) -> bool:
    """Telefone brasileiro com DDD: 10 dígitos (fixo) ou 11 (celular, 0800)."""
    return len(digits) in (10, 11)


def format_phone(value: str | None) -> str:
    """
    Telefone para exibir: "(24) 2242-0000", "(24) 99999-9116" ou "0800 123 4567"

    O que não for telefone brasileiro volta como veio.
    """
    digits = normalize_phone(value)
    if _NATIONAL_SERVICE.match(digits) and len(digits) == 11:
        return f"{digits[:4]} {digits[4:7]} {digits[7:]}"
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    return value or ""
