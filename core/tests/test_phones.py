"""Telefones gravados só com dígitos (``PhoneField``) e formatados na exibição."""

from __future__ import annotations

import pytest
from rest_framework import serializers

from core.classes.serializer_fields import PhoneField
from core.models import ContactMessage
from core.services.phones import format_phone, normalize_phone
from core.tests.test_public_forms import BASE, portal, sent  # noqa: F401 - fixtures


@pytest.mark.parametrize(
    ("typed", "digits"),
    [
        ("(24) 99999-9116", "24999999116"),
        ("+55 (24) 99999-9116", "24999999116"),
        ("5524922224299", "24922224299"),
        ("024 2242-0000", "2422420000"),
        ("0800 123 4567", "08001234567"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_phone(typed, digits):
    assert normalize_phone(typed) == digits


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("24999999116", "(24) 99999-9116"),
        ("2422420000", "(24) 2242-0000"),
        ("(24) 2242-0000", "(24) 2242-0000"),
        ("5524922224299", "(24) 92222-4299"),
        ("08001234567", "0800 123 4567"),
        ("12345", "12345"),
        ("", ""),
    ],
)
def test_format_phone(stored, shown):
    assert format_phone(stored) == shown


def test_phone_field_requires_area_code_unless_lead():
    strict = PhoneField(required=False, allow_blank=True)
    assert strict.run_validation("(24) 99999-9116") == "24999999116"
    assert strict.run_validation("") == ""
    with pytest.raises(serializers.ValidationError):
        strict.run_validation("9999-9116")

    lead = PhoneField(require_area_code=False, required=False, allow_blank=True)
    assert lead.run_validation("9999-9116") == "99999116"


def test_contact_form_stores_only_digits_and_email_shows_mask(api_client, portal, sent, django_capture_on_commit_callbacks):  # noqa: F811
    with django_capture_on_commit_callbacks(execute=True):
        r = api_client.post(
            f"{BASE}/contact-messages/",
            {"name": "Bia", "email": "bia@v.test", "phone": "(24) 99999-9116", "subject": "Dúvida", "message": "Oi"},
            format="json",
        )

    assert r.status_code == 201, r.content
    assert ContactMessage.objects.get().phone == "24999999116"
    rows = sent[0]["context"]["rows"]
    assert {"label": "Telefone", "value": "(24) 99999-9116"} in rows
