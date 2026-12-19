"""Turning bad input into answers the AI can act on, and reading tool arguments defensively.

The runner reports any exception other than ``ToolError`` as an internal error, which tells the AI nothing. Input
mistakes surface from deep inside Django (a malformed UUID in ``filter``, an unknown pk, a model ``clean``), so every
generic tool runs under ``guarded`` and those become ``ToolError`` messages instead. MCP clients do not validate
arguments against the input schema reliably, so the readers below check types again.
"""

import functools

from django.core.exceptions import FieldError, ObjectDoesNotExist, PermissionDenied, ValidationError

from ...core import PermissionDeniedError, ToolError


def guarded(func):
    """Wrap a tool handler or preview so input errors become ``ToolError`` and refusals ``PermissionDeniedError``."""

    @functools.wraps(func)
    def wrapper(ctx, arguments):
        try:
            return func(ctx, arguments)
        except ToolError:
            raise
        except PermissionDenied as exc:
            raise PermissionDeniedError(str(exc) or "I2G Admin does not allow this.") from exc
        except ObjectDoesNotExist as exc:
            raise ToolError(f"Not found: {exc}") from exc
        except ValidationError as exc:
            raise ToolError("Invalid input: " + "; ".join(str(m) for m in exc.messages)) from exc
        except (FieldError, ValueError) as exc:
            raise ToolError(f"Invalid input: {exc}") from exc

    return wrapper


def text_arg(arguments: dict, name: str, *, required: bool = True) -> str | None:
    value = arguments.get(name)
    if value is None or value == "":
        if required:
            raise ToolError(f"'{name}' is required.")
        return None
    if not isinstance(value, str | int) or isinstance(value, bool):
        raise ToolError(f"'{name}' must be a string.")
    return str(value)


def dict_arg(arguments: dict, name: str, *, required: bool = False) -> dict:
    value = arguments.get(name)
    if value is None:
        if required:
            raise ToolError(f"'{name}' is required: an object of field name to value.")
        return {}
    if not isinstance(value, dict):
        raise ToolError(f"'{name}' must be an object of field name to value.")
    return value


def list_arg(arguments: dict, name: str) -> list | None:
    value = arguments.get(name)
    if value is None:
        return None
    if not isinstance(value, list):
        raise ToolError(f"'{name}' must be a list.")
    return value


def int_arg(arguments: dict, name: str, *, default: int, low: int, high: int) -> int:
    value = arguments.get(name, default)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolError(f"'{name}' must be a whole number from {low} to {high}.")
    return value
