"""Building blocks of the field registry: config keys, field types, shared limits and cross-field checks."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

ITEM_ID_PATTERN = r"^[a-z][a-z0-9_]{2,39}$"
OPTION_ID_PATTERN = r"^[a-z0-9_]{1,40}$"
# Ids match the patterns but name JavaScript object internals; the SPA and the builder key plain objects by id.
RESERVED_IDS = frozenset({"constructor", "prototype", "__proto__"})

MAX_ITEMS = 200
MAX_OPTIONS = 100
MAX_DOMAINS = 20
LABEL_MAX = 300
HELP_TEXT_MAX = 2000
TEXT_MAX = 2000
PLACEHOLDER_MAX = 200
ERROR_MESSAGE_MAX = 300
OPTION_LABEL_MAX = 200

ACCESS_MODES = ("public", "login_required", "restricted")
ACCOUNT_ACCESS_MODES = ("login_required", "restricted")
SOURCES = ("user_input", "member_profile")
VERIFICATION_MODES = ("none", "required")

CATEGORY_LABELS = {
    "text": "Text and identity",
    "choice": "Numeric and choice",
    "temporal": "Date and time",
    "other": "Other inputs",
    "layout": "Layout",
}

# Config key kinds the admin builder knows how to render.
CONFIG_KINDS = (
    "int",
    "number",
    "text",
    "textarea",
    "bool",
    "select",
    "options",
    "domains",
    "filetypes",
    "date",
    "time",
    "datetime",
)

# A cross-field check receives the normalized config and returns error messages.
ConfigCheck = Callable[[dict], list[str]]


@dataclass(frozen=True)
class ConfigKey:
    """One type-specific setting. ``default`` is used when the key is missing, null or blank."""

    key: str
    label: str
    kind: str
    default: Any = None
    min: int | float | None = None
    max: int | float | None = None
    choices: tuple[tuple[Any, str], ...] = ()
    help: str = ""
    required: bool = False
    max_length: int | None = None  # text / textarea
    max_items: int | None = None  # options / domains
    format: str = ""  # "link" for text keys holding a URL

    def default_value(self) -> Any:
        """A fresh copy of the default (lists are stored as tuples to keep the registry immutable)."""
        return list(self.default) if isinstance(self.default, tuple) else self.default


@dataclass(frozen=True)
class FieldType:
    """A question or layout type of the dynamic form registry."""

    type: str
    label: str
    category: str
    has_answer: bool = True
    supports_placeholder: bool = False
    supports_default: bool = False
    profile_fields: tuple[str, ...] = ()  # allowed account mappings (``source: member_profile``)
    supports_verification: bool = False
    config_spec: tuple[ConfigKey, ...] = ()
    checks: tuple[ConfigCheck, ...] = ()
    default_kind: str | None = None  # builder input used for ``default``
    export_group: str = "text"  # see compatible_type_group()
    layout_fields: tuple[str, ...] = ()  # layout items: which of "label"/"text" the builder shows
    required_layout_fields: tuple[str, ...] = ()
    description: str = ""  # one-line hint shown in the builder's type palette

    @property
    def supports_source(self) -> bool:
        return bool(self.profile_fields)

    @property
    def is_layout(self) -> bool:
        return not self.has_answer

    def config_key(self, key: str) -> ConfigKey | None:
        return next((spec for spec in self.config_spec if spec.key == key), None)

    def config_defaults(self) -> dict:
        return {spec.key: spec.default_value() for spec in self.config_spec}

    def resolve_config(self, config: dict | None) -> dict:
        """The stored config completed with defaults for missing or null keys (old versions stay readable)."""
        resolved = self.config_defaults()
        for key, value in (config or {}).items():
            if key in resolved and value is not None:
                resolved[key] = value
        return resolved


def describe_check(rule: dict):
    """Attach a JSON description of a cross-field check (``check.rule``) so the builder can mirror it."""

    def decorate(check: ConfigCheck) -> ConfigCheck:
        check.rule = rule
        return check

    return decorate


def ordered(low_key: str, high_key: str, message: str) -> ConfigCheck:
    """``config[low_key] <= config[high_key]`` when both are set."""

    @describe_check({"rule": "ordered", "low": low_key, "high": high_key, "message": message})
    def check(config: dict) -> list[str]:
        low, high = config.get(low_key), config.get(high_key)
        if low is not None and high is not None and low > high:
            return [message]
        return []

    return check


def requires(key: str, needed_key: str, message: str) -> ConfigCheck:
    """``config[key]`` may only be truthy when ``config[needed_key]`` is truthy too."""

    @describe_check({"rule": "requires", "key": key, "needs": needed_key, "message": message})
    def check(config: dict) -> list[str]:
        if config.get(key) and not config.get(needed_key):
            return [message]
        return []

    return check
