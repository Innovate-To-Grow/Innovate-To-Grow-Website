"""Date/time, file upload, consent and layout types."""

from .base import TEXT_MAX, ConfigKey, FieldType, ordered, requires

FILE_TYPE_CHOICES = (
    ("pdf", "PDF (.pdf)"),
    ("docx", "Word (.docx)"),
    ("xlsx", "Excel (.xlsx)"),
    ("pptx", "PowerPoint (.pptx)"),
    ("png", "PNG image (.png)"),
    ("jpeg", "JPEG image (.jpg, .jpeg)"),
    ("txt", "Plain text (.txt)"),
    ("csv", "CSV (.csv)"),
)
DEFAULT_FILE_TYPES = ("pdf", "docx", "png", "jpeg")


def _temporal(type_: str, label: str, kind: str, suffix: str, *, default: bool, description: str) -> FieldType:
    low, high = f"min_{suffix}", f"max_{suffix}"
    return FieldType(
        type=type_,
        label=label,
        category="temporal",
        supports_default=default,
        default_kind=kind if default else None,
        export_group=type_,
        config_spec=(
            ConfigKey(low, "Earliest allowed", kind, help="Leave blank for no limit."),
            ConfigKey(high, "Latest allowed", kind, help="Leave blank for no limit."),
        ),
        checks=(ordered(low, high, "The earliest allowed value cannot be after the latest allowed value."),),
        description=description,
    )


def _layout(type_: str, label: str, fields: tuple[str, ...], required: tuple[str, ...], description: str):
    return FieldType(
        type=type_,
        label=label,
        category="layout",
        has_answer=False,
        export_group="layout",
        layout_fields=fields,
        required_layout_fields=required,
        description=description,
    )


OTHER_TYPES = (
    _temporal("date", "Date", "date", "date", default=True, description="A calendar date."),
    _temporal("time", "Time", "time", "time", default=True, description="A time of day (24-hour)."),
    _temporal(
        "datetime",
        "Date and time",
        "datetime",
        "datetime",
        default=False,
        description="A date and time in the site timezone (America/Los_Angeles).",
    ),
    FieldType(
        type="file_upload",
        label="File upload",
        category="other",
        export_group="file",
        config_spec=(
            ConfigKey(
                "allowed_types",
                "Allowed file types",
                "filetypes",
                default=DEFAULT_FILE_TYPES,
                choices=FILE_TYPE_CHOICES,
            ),
            ConfigKey("max_files", "Maximum number of files", "int", default=1, min=1, max=10),
            ConfigKey("max_file_size_mb", "Maximum size per file (MB)", "int", default=10, min=1, max=25),
        ),
        description="Private file attachments (documents and images).",
    ),
    FieldType(
        type="consent",
        label="Consent / agreement",
        category="other",
        export_group="consent",
        config_spec=(
            ConfigKey("statement", "Statement", "textarea", required=True, max_length=TEXT_MAX),
            ConfigKey(
                "link_url",
                "Link URL",
                "text",
                default="",
                max_length=500,
                format="link",
                help="Optional link to the full terms: a path on this site (/terms) or an https:// URL.",
            ),
            ConfigKey("link_label", "Link text", "text", default="", max_length=100),
        ),
        checks=(requires("link_label", "link_url", "Add a link URL or remove the link text."),),
        description="A checkbox the respondent ticks to agree to a statement.",
    ),
    _layout("section", "Section", ("label", "text"), (), "Groups the questions that follow under a title."),
    _layout("page_break", "Page break", (), (), "Starts a new page; respondents move through pages in order."),
    _layout("heading", "Heading", ("label", "text"), ("label",), "A title between questions."),
    _layout("description", "Description", ("text",), ("text",), "A paragraph of explanatory text."),
    _layout("divider", "Divider", (), (), "A horizontal line."),
)
