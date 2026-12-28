"""What the runner checks in a call's arguments before its tool runs.

Every input schema is published closed (``additionalProperties: false``, ``Tool.schema``) and the server holds the
call to it: an argument the tool does not declare is refused, never ignored. Ignoring it would run the call as if it
had not been given: a misspelled ``filter`` would list every row, an invented ``dry_run`` would still write, and a
``position`` the tool calls ``index`` would put the block at the end. A write is also refused when any text in its
arguments holds the mark of a value an MCP answer cut (``results.CUT_MARK``): storing it would replace the whole
value with the cut copy.
"""

from .base import READ, ToolError
from .results import CUT_HINTS, CUT_MARK


def check_arguments(tool, arguments: dict) -> None:
    """Refuse ``arguments`` (a call's) when they name an argument ``tool`` does not declare, or when a write would
    store text an MCP answer cut."""
    schema = tool.schema()
    declared = list(schema["properties"])
    unknown = [name for name in arguments if name not in declared]
    if unknown and schema.get("additionalProperties") is False:
        names = ", ".join(f"'{name}'" for name in unknown)
        noun = "argument" if len(unknown) == 1 else "arguments"
        if declared:
            accepted = (
                f"Its arguments are: {', '.join(declared)}. Check the spelling and call it again with only those."
            )
        else:
            accepted = f"{tool.name} takes no arguments: call it again without any."
        raise ToolError(f"Unknown {noun} {names} for {tool.name}, so nothing was done. {accepted}")
    if tool.access != READ:
        where = cut_value_path(arguments)
        if where is not None:
            if tool.name in {"cms_replace_blocks", "cms_update_block", "cms_insert_block", "cms_create_page"}:
                raise ToolError(f"Nothing was changed. {where} contains a cut value. {CUT_HINTS['cms_get_page']}")
            raise ToolError(
                f"Nothing was changed: {where} holds text an MCP answer cut (it contains '{CUT_MARK}'), so the write "
                "would store the cut copy instead of the whole value. Send the whole value, or leave that field out "
                "to keep what is stored."
            )


def cut_value_path(value, path: str = "") -> str | None:
    """Where in ``value`` a text holds ``CUT_MARK`` (e.g. ``blocks[0].data.body_html``), or None."""
    if isinstance(value, str):
        return (path or "the value") if CUT_MARK in value else None
    if isinstance(value, dict):
        items = ((f"{path}.{key}" if path else str(key), item) for key, item in value.items())
    elif isinstance(value, list | tuple):
        items = ((f"{path}[{index}]", item) for index, item in enumerate(value))
    else:
        return None
    for item_path, item in items:
        found = cut_value_path(item, item_path)
        if found is not None:
            return found
    return None
