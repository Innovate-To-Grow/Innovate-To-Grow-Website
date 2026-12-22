"""Numeric and choice question types."""

from ..common.values import NUMBER_LIMIT
from .base import MAX_OPTIONS, ConfigKey, FieldType, describe_check, ordered

_LIMIT = int(NUMBER_LIMIT)


def _options_key() -> ConfigKey:
    return ConfigKey(
        "options",
        "Options",
        "options",
        default=(),
        required=True,
        max_items=MAX_OPTIONS,
        help="Each option keeps a stable id; renaming an option does not change earlier answers.",
    )


_WHOLE_BOUNDS_MESSAGE = "Minimum and maximum must be whole numbers when only whole numbers are accepted."
_SELECTION_ORDER_MESSAGE = "Minimum selections cannot be greater than maximum selections."
_SELECTION_COUNT_MESSAGE = "Selection limits cannot be greater than the number of options."


@describe_check(
    {"rule": "whole_bounds", "when": "integer_only", "keys": ["min", "max"], "message": _WHOLE_BOUNDS_MESSAGE}
)
def _whole_bounds(config: dict) -> list[str]:
    if not config.get("integer_only"):
        return []
    bounds = [config.get("min"), config.get("max")]
    if any(value is not None and value != int(value) for value in bounds):
        return [_WHOLE_BOUNDS_MESSAGE]
    return []


@describe_check(
    {
        "rule": "selection_limits",
        "low": "min_selections",
        "high": "max_selections",
        "count_of": "options",
        "message": _SELECTION_ORDER_MESSAGE,
        "count_message": _SELECTION_COUNT_MESSAGE,
    }
)
def _selection_limits(config: dict) -> list[str]:
    count = len(config.get("options") or [])
    low, high = config.get("min_selections"), config.get("max_selections")
    errors = []
    if low is not None and high is not None and low > high:
        errors.append(_SELECTION_ORDER_MESSAGE)
    if (low is not None and low > count) or (high is not None and high > count):
        errors.append(_SELECTION_COUNT_MESSAGE)
    return errors


def _choice_type(type_: str, label: str, *, placeholder: bool, description: str) -> FieldType:
    return FieldType(
        type=type_,
        label=label,
        category="choice",
        supports_placeholder=placeholder,
        supports_default=True,
        default_kind="option",
        export_group="choice",
        config_spec=(_options_key(),),
        description=description,
    )


CHOICE_TYPES = (
    FieldType(
        type="number",
        label="Number",
        category="choice",
        supports_placeholder=True,
        supports_default=True,
        default_kind="number",
        export_group="number",
        config_spec=(
            ConfigKey("min", "Minimum", "number", min=-_LIMIT, max=_LIMIT, help="Leave blank for no minimum."),
            ConfigKey("max", "Maximum", "number", min=-_LIMIT, max=_LIMIT, help="Leave blank for no maximum."),
            ConfigKey("integer_only", "Whole numbers only", "bool", default=False),
            ConfigKey("decimal_places", "Decimal places allowed", "int", default=2, min=0, max=6),
        ),
        checks=(ordered("min", "max", "Minimum cannot be greater than maximum."), _whole_bounds),
        description="A number with optional limits.",
    ),
    _choice_type("single_choice", "Single choice", placeholder=False, description="Pick one option (radio buttons)."),
    FieldType(
        type="checkboxes",
        label="Checkboxes",
        category="choice",
        supports_default=True,
        default_kind="options",
        export_group="choice",
        config_spec=(
            _options_key(),
            ConfigKey("min_selections", "Minimum selections", "int", min=0, max=MAX_OPTIONS),
            ConfigKey("max_selections", "Maximum selections", "int", min=1, max=MAX_OPTIONS),
        ),
        checks=(_selection_limits,),
        description="Pick any number of options.",
    ),
    _choice_type("dropdown", "Dropdown", placeholder=True, description="Pick one option from a list."),
    FieldType(
        type="yes_no",
        label="Yes / No",
        category="choice",
        supports_default=True,
        default_kind="bool",
        export_group="bool",
        description="A yes or no answer.",
    ),
    FieldType(
        type="rating",
        label="Rating",
        category="choice",
        supports_default=True,
        default_kind="int",
        export_group="scale",
        config_spec=(ConfigKey("max", "Highest rating", "int", default=5, min=3, max=10),),
        description="A star rating from 1 to the highest rating.",
    ),
    FieldType(
        type="linear_scale",
        label="Linear scale",
        category="choice",
        supports_default=True,
        default_kind="int",
        export_group="scale",
        config_spec=(
            ConfigKey("min", "Scale starts at", "select", default=1, choices=((0, "0"), (1, "1"))),
            ConfigKey("max", "Scale ends at", "int", default=5, min=2, max=10),
            ConfigKey("min_label", "Label for the lowest value", "text", default="", max_length=60),
            ConfigKey("max_label", "Label for the highest value", "text", default="", max_length=60),
        ),
        description="A numbered scale with optional end labels.",
    ),
)
