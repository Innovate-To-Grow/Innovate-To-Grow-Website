"""validate_settings(): the versioned form settings (submission limit, confirmation, save/resume, editing)."""

from ..common.errors import ALL_KEY, ErrorBag, InvalidValue
from ..common.plain_text import clean_redirect, clean_text
from ..common.values import is_int
from ..registry.base import ACCOUNT_ACCESS_MODES, TEXT_MAX

DEFAULT_CONFIRMATION_MESSAGE = "Thank you! Your response has been recorded."
SUBMISSION_LIMIT_MODES = ("multiple", "one_per_account", "one_per_email", "one_per_phone")
CONFIRMATION_TYPES = ("message", "redirect")
REDIRECT_MAX = 500
LOGIN_MESSAGE = "This option needs Login Required or Restricted access."
_LIMIT_FIELD_TYPES = {"one_per_email": "email", "one_per_phone": "phone"}
_BOUNDS = {"edit_window_hours": (1, 2160), "max_total_upload_mb": (1, 100)}

DEFAULT_SETTINGS = {
    "submission_limit": {"mode": "multiple", "field_id": None},
    "confirmation": {"type": "message", "message": DEFAULT_CONFIRMATION_MESSAGE, "redirect_url": ""},
    "allow_save_resume": False,
    "allow_response_editing": False,
    "edit_window_hours": 72,
    "max_total_upload_mb": 50,
}


def default_settings() -> dict:
    return {key: dict(value) if isinstance(value, dict) else value for key, value in DEFAULT_SETTINGS.items()}


def _object(raw, keys: set[str], key: str, bag: ErrorBag) -> dict:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        bag.add(key, "These settings must be an object.")
        return {}
    for unknown in sorted(str(name) for name in raw if name not in keys):
        bag.add(key, f'Unknown setting "{unknown[:40]}".')
    return raw


def _limit_field_error(mode: str, field_id, items) -> str | None:
    wanted = _LIMIT_FIELD_TYPES[mode]
    item = next((i for i in items or [] if isinstance(i, dict) and i.get("id") == field_id), None)
    if not isinstance(field_id, str) or item is None or item.get("type") != wanted:
        return f"Choose the {wanted} question that identifies each respondent."
    verification = item.get("verification") if isinstance(item.get("verification"), dict) else {}
    if item.get("required") is not True or verification.get("mode") != "required":
        return f"The {wanted} question used for the limit must be required and verified."
    return None


def _clean_limit(raw, items, access_mode: str, bag: ErrorBag) -> dict:
    data = _object(raw, {"mode", "field_id"}, "submission_limit", bag)
    mode = data.get("mode") or "multiple"
    if mode not in SUBMISSION_LIMIT_MODES:
        bag.add("submission_limit", "Choose a valid submission limit.")
        return dict(DEFAULT_SETTINGS["submission_limit"])
    if mode == "one_per_account" and access_mode not in ACCOUNT_ACCESS_MODES:
        bag.add("submission_limit", LOGIN_MESSAGE)
    if mode not in _LIMIT_FIELD_TYPES:
        return {"mode": mode, "field_id": None}
    error = _limit_field_error(mode, data.get("field_id"), items)
    if error:
        bag.add("submission_limit", error)
    return {"mode": mode, "field_id": data.get("field_id") if not error else None}


def _clean_confirmation(raw, bag: ErrorBag) -> dict:
    data = _object(raw, {"type", "message", "redirect_url"}, "confirmation", bag)
    kind = data.get("type") or "message"
    if kind not in CONFIRMATION_TYPES:
        bag.add("confirmation", "Choose a message or a redirect.")
        kind = "message"
    try:
        message = clean_text(data.get("message"), max_length=TEXT_MAX, multiline=True, label="Confirmation message")
        redirect_url = clean_redirect(data.get("redirect_url"), max_length=REDIRECT_MAX, label="Redirect URL")
    except InvalidValue as exc:
        bag.add("confirmation", exc.message)
        return dict(DEFAULT_SETTINGS["confirmation"])
    if kind == "redirect" and not redirect_url:
        bag.add("confirmation", "Enter the URL to redirect respondents to.")
    return {"type": kind, "message": message or DEFAULT_CONFIRMATION_MESSAGE, "redirect_url": redirect_url}


def _clean_flag(settings: dict, key: str, access_mode: str, bag: ErrorBag) -> bool:
    value = settings.get(key)
    if value is None:
        return False
    if not isinstance(value, bool):
        bag.add(key, "Choose yes or no.")
        return False
    if value and access_mode not in ACCOUNT_ACCESS_MODES:
        bag.add(key, LOGIN_MESSAGE)
    return value


def _clean_bounded(settings: dict, key: str, bag: ErrorBag) -> int:
    value = settings.get(key)
    if value is None:
        return DEFAULT_SETTINGS[key]
    low, high = _BOUNDS[key]
    if not is_int(value) or not low <= value <= high:
        bag.add(key, f"Enter a whole number between {low} and {high}.")
        return DEFAULT_SETTINGS[key]
    return value


def validate_settings(settings, *, items, access_mode: str = "public") -> dict:
    """Return complete normalized settings or raise SchemaError keyed by setting name (or "__all__").

    ``items`` are the form's (normalized) items; ``access_mode`` is the form's access mode — it defaults to
    "public", so options that need a signed-in respondent are refused unless the caller passes it.
    """
    bag = ErrorBag()
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        bag.add(ALL_KEY, "The settings must be an object.")
        bag.raise_if_any()
    for unknown in sorted(str(key) for key in settings if key not in DEFAULT_SETTINGS):
        bag.add(unknown[:40], "Unknown setting.")
    normalized = {
        "submission_limit": _clean_limit(settings.get("submission_limit"), items, access_mode, bag),
        "confirmation": _clean_confirmation(settings.get("confirmation"), bag),
        "allow_save_resume": _clean_flag(settings, "allow_save_resume", access_mode, bag),
        "allow_response_editing": _clean_flag(settings, "allow_response_editing", access_mode, bag),
        "edit_window_hours": _clean_bounded(settings, "edit_window_hours", bag),
        "max_total_upload_mb": _clean_bounded(settings, "max_total_upload_mb", bag),
    }
    bag.raise_if_any()
    return normalized
