"""Reading a published version: its items and settings, and the small JSON shapes the API returns for it."""

from rest_framework.fields import DateTimeField

from apps.dynamic_forms.services.schema import default_settings, is_question

_DATETIME = DateTimeField()
VERIFIABLE_TYPES = frozenset({"email", "phone"})


def iso(value) -> str | None:
    """An ISO 8601 timestamp exactly as the rest of the API renders it (``None`` stays ``None``)."""
    return _DATETIME.to_representation(value) if value is not None else None


def version_ref(version) -> dict:
    return {"id": str(version.pk), "number": version.number}


def version_items(version) -> list[dict]:
    schema = version.schema if isinstance(version.schema, dict) else {}
    items = schema.get("items")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def version_text(version, form, key: str) -> str:
    """The ``title`` or ``description`` respondents see: the published version's (``key`` of its schema), falling back
    to the form row for a version published before these were versioned."""
    schema = version.schema if version is not None and isinstance(version.schema, dict) else {}
    value = schema.get(key)
    return value if isinstance(value, str) else getattr(form, key)


def version_settings(version) -> dict:
    """The version's settings over the defaults (versions store normalized settings; defaults keep old rows safe)."""
    settings = default_settings()
    stored = version.settings if isinstance(version.settings, dict) else {}
    for key, value in stored.items():
        if key in settings:
            settings[key] = value
    return settings


def questions_by_id(items) -> dict[str, dict]:
    return {item["id"]: item for item in items if is_question(item) and isinstance(item.get("id"), str)}


def is_member_profile(item: dict) -> bool:
    return item.get("source") == "member_profile"


def requires_verification(item: dict) -> bool:
    verification = item.get("verification") if isinstance(item.get("verification"), dict) else {}
    return item.get("type") in VERIFIABLE_TYPES and verification.get("mode") == "required"


def accepts_account_verified(item: dict) -> bool:
    verification = item.get("verification") if isinstance(item.get("verification"), dict) else {}
    return verification.get("accept_account_verified", True) is not False


def has_member_profile(items) -> bool:
    return any(is_member_profile(item) for item in questions_by_id(items).values())
