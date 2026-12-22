"""Answer columns across form versions: one column group per (question id, compatible type group).

A question keeps its column through renames and reorders (same id); an incompatible type change (another
``compatible_type_group``) gets its own column, marked "(as <type>)"; a question no longer in the draft or the
published version is appended at the end, marked "(retired)". Columns follow the current draft order (then the
published order for questions removed from the draft but still live). Header labels are the wording of the newest
version the exported responses used. Different questions with the same header, or a question whose header is one of
the fixed columns' ("Number"), get their id appended: "Name [q_a]".
"""

from dataclasses import dataclass

from apps.dynamic_forms.services.answers import export_suffixes
from apps.dynamic_forms.services.schema import LAYOUT_TYPES, compatible_type_group, get_field_type


@dataclass(frozen=True)
class AnswerKey:
    item_id: str
    group: str
    type: str
    header: str
    suffixes: tuple[str, ...]


@dataclass
class _Seen:
    item_id: str
    group: str
    type: str
    label: str
    version: int
    position: int


def _questions(items) -> list[dict]:
    """Answer-bearing items; a type no longer in the registry still counts, so its answers stay exportable."""
    return [
        item
        for item in items or []
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item.get("type") not in LAYOUT_TYPES
    ]


def current_groups(draft_items, published_items) -> dict[str, tuple[int, str]]:
    """``{question id: (order, type group)}`` of the current design: the draft, then live-only questions."""
    current: dict[str, tuple[int, str]] = {}
    for item in [*_questions(draft_items), *_questions(published_items)]:
        if item["id"] not in current:
            current[item["id"]] = (len(current), compatible_type_group(item.get("type")))
    return current


def _seen_keys(versions) -> dict[tuple[str, str], _Seen]:
    """Every (id, group) of the given ``(number, items)`` versions, described by the newest version having it."""
    seen: dict[tuple[str, str], _Seen] = {}
    for number, items in sorted(versions, key=lambda version: version[0], reverse=True):
        for position, item in enumerate(_questions(items)):
            group = compatible_type_group(item.get("type"))
            key = (item["id"], group)
            if key not in seen:
                label = " ".join(str(item.get("label") or "").split()) or item["id"]
                seen[key] = _Seen(item["id"], group, str(item.get("type")), label, number, position)
    return seen


def _type_label(type_: str) -> str:
    field_type = get_field_type(type_)
    return field_type.label if field_type else type_


def _header(entry: _Seen, *, retired: bool, as_type: bool) -> str:
    markers = (["retired"] if retired else []) + ([f"as {_type_label(entry.type)}"] if as_type else [])
    return f"{entry.label} ({', '.join(markers)})" if markers else entry.label


def _sort_key(entry: _Seen, current) -> tuple:
    if entry.item_id in current:
        order, group = current[entry.item_id]
        return (0, order, entry.group != group, -entry.version, entry.position)
    return (1, -entry.version, entry.position, entry.item_id, entry.group)


def _disambiguate(headers: list[tuple[_Seen, str]], reserved=()) -> list[str]:
    # A reserved header (a fixed column's) has an owner of its own, so a question using it is always told apart.
    owners: dict[str, set[str]] = {header.casefold(): {""} for header in reserved}
    for entry, header in headers:
        owners.setdefault(header.casefold(), set()).add(entry.item_id)
    return [
        f"{header} [{entry.item_id}]" if len(owners[header.casefold()]) > 1 else header for entry, header in headers
    ]


def answer_keys(versions, *, draft_items=None, published_items=None, reserved=()) -> list[AnswerKey]:
    """Ordered answer column groups for responses submitted on ``versions`` (``[(number, items), ...]``);
    ``reserved`` lists headers already taken by other columns."""
    current = current_groups(draft_items, published_items)
    seen = sorted(_seen_keys(versions).values(), key=lambda entry: _sort_key(entry, current))
    groups_per_id: dict[str, int] = {}
    for entry in seen:
        groups_per_id[entry.item_id] = groups_per_id.get(entry.item_id, 0) + 1
    headers = []
    for entry in seen:
        live = current.get(entry.item_id)
        retired = live is None
        as_type = (not retired and live[1] != entry.group) or (retired and groups_per_id[entry.item_id] > 1)
        headers.append((entry, _header(entry, retired=retired, as_type=as_type)))
    return [
        AnswerKey(entry.item_id, entry.group, entry.type, header, export_suffixes(entry.type))
        for (entry, _plain), header in zip(headers, _disambiguate(headers, reserved), strict=True)
    ]
