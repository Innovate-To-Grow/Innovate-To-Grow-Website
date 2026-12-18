"""Text and identity question types."""

from .base import MAX_DOMAINS, ConfigKey, FieldType, ordered, requires

PATTERN_CHOICES = (
    (None, "Any text"),
    ("letters", "Letters and spaces only"),
    ("digits", "Digits only (0-9)"),
    ("alphanumeric", "Letters, digits and spaces only"),
    ("no_spaces", "No spaces"),
)

_LENGTH_ORDER = ordered("min_length", "max_length", "Minimum length cannot be greater than maximum length.")


def _max_length(default: int) -> ConfigKey:
    return ConfigKey("max_length", "Maximum length", "int", default=default, min=1, max=255)


def _name_type(type_: str, label: str, *, default_length: int, description: str) -> FieldType:
    return FieldType(
        type=type_,
        label=label,
        category="text",
        supports_placeholder=True,
        profile_fields=(type_,),
        config_spec=(_max_length(default_length),),
        description=description,
    )


TEXT_TYPES = (
    FieldType(
        type="short_text",
        label="Short answer",
        category="text",
        supports_placeholder=True,
        supports_default=True,
        default_kind="text",
        config_spec=(
            ConfigKey("min_length", "Minimum length", "int", min=0, max=500, help="Leave blank for no minimum."),
            ConfigKey("max_length", "Maximum length", "int", default=300, min=1, max=500),
            ConfigKey(
                "pattern",
                "Allowed characters",
                "select",
                choices=PATTERN_CHOICES,
                help="Preset rules only; custom expressions are not supported.",
            ),
        ),
        checks=(_LENGTH_ORDER,),
        description="One line of text.",
    ),
    FieldType(
        type="paragraph",
        label="Paragraph",
        category="text",
        supports_placeholder=True,
        supports_default=True,
        default_kind="textarea",
        config_spec=(
            ConfigKey("min_length", "Minimum length", "int", min=0, max=10000, help="Leave blank for no minimum."),
            ConfigKey("max_length", "Maximum length", "int", default=5000, min=1, max=10000),
        ),
        checks=(_LENGTH_ORDER,),
        description="Several lines of text.",
    ),
    FieldType(
        type="full_name",
        label="Full name",
        category="text",
        profile_fields=("full_name",),
        export_group="name",
        config_spec=(
            ConfigKey("show_middle", "Ask for a middle name", "bool", default=True),
            ConfigKey("require_middle", "Middle name is required", "bool", default=False),
        ),
        checks=(requires("require_middle", "show_middle", "A required middle name must also be shown."),),
        description="First, middle and last name as separate parts.",
    ),
    _name_type("first_name", "First name", default_length=150, description="A first (given) name."),
    _name_type("middle_name", "Middle name", default_length=150, description="A middle name."),
    _name_type("last_name", "Last name", default_length=150, description="A last (family) name."),
    _name_type("organization", "Organization", default_length=255, description="A company or organization."),
    _name_type("job_title", "Job title", default_length=255, description="A job title or position."),
    FieldType(
        type="email",
        label="Email",
        category="text",
        supports_placeholder=True,
        profile_fields=("email",),
        supports_verification=True,
        export_group="email",
        config_spec=(
            ConfigKey(
                "allowed_domains",
                "Allowed email domains",
                "domains",
                default=(),
                max_items=MAX_DOMAINS,
                help="Optional, e.g. ucmerced.edu. Subdomains are accepted too. Leave empty to allow any domain.",
            ),
        ),
        description="An email address, optionally verified with a code.",
    ),
    FieldType(
        type="phone",
        label="Phone",
        category="text",
        supports_placeholder=True,
        profile_fields=("phone",),
        supports_verification=True,
        export_group="phone",
        description="A 10-digit US phone number, optionally verified by text message.",
    ),
    FieldType(
        type="url",
        label="Website (URL)",
        category="text",
        supports_placeholder=True,
        description="A web address starting with http:// or https://.",
    ),
)
