"""The records list's query string as a filtered, totally ordered queryset (``GET /admin-api/records/<app>/<model>/``).

The CLI sends every ``--filter key=value`` value as text. Django would iterate an ``in`` or ``range`` string character
by character and refuses a string for ``isnull``, so those values are read here: ``in`` and ``range`` split on commas
(``range`` takes exactly two), ``isnull`` reads true/false. A filter key may not start with ``-``, which only reverses
an ordering. The ordering always ends with the primary key, so rows that tie on the requested (or the model's
default) ordering come back in one order on every ``LIMIT``/``OFFSET`` page and auto-pagination neither repeats nor
skips them.
"""

from apps.core.services.db_tools.safe_orm import ActionRequestError, validate_query_key

TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def parse_filters(raw_filters: list[str], safe_names: set[str]) -> dict:
    filters = {}
    for raw in raw_filters:
        if "=" not in raw:
            raise ActionRequestError("filter must be in 'key=value' form.")
        key, value = raw.split("=", 1)
        if key.startswith("-"):
            raise ActionRequestError(f"Filter '{key}' is not allowed: '-' only reverses an ordering.")
        validate_query_key(key, safe_names)
        filters[key] = filter_value(key, value)
    return filters


def filter_value(key: str, value: str):
    """The value to filter ``key`` (``field`` or ``field__lookup``) by, read from the query string's text."""
    lookup = key.partition("__")[2]
    if lookup == "in":
        return value.split(",")
    if lookup == "range":
        bounds = value.split(",")
        if len(bounds) != 2:
            raise ActionRequestError(f"Filter '{key}' takes two comma-separated values: low,high.")
        return bounds
    if lookup == "isnull":
        text = value.strip().lower()
        if text not in TRUE_VALUES | FALSE_VALUES:
            raise ActionRequestError(f"Filter '{key}' must be true or false.")
        return text in TRUE_VALUES
    return value


def ordered(queryset, orderings: list[str]):
    """``queryset`` in the requested order, else the model's default one, then by primary key."""
    return queryset.order_by(*(orderings or queryset.model._meta.ordering), "pk")
