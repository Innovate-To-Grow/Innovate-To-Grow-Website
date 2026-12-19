"""Two-step confirmation of destructive calls: preview + one-time code bound to the connection, tool and arguments."""

import hashlib
import json
from datetime import timedelta

from django.utils import timezone

from apps.mcp_server.models import McpConfirmation
from apps.mcp_server.models.secrets import generate_secret, hash_secret

from .base import ToolError

CONFIRMATION_TTL = timedelta(minutes=10)
CODE_PREFIX = "confirm_"


def arguments_hash(arguments: dict) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def issue_confirmation(connection, tool_name: str, arguments: dict) -> tuple[str, int]:
    raw = generate_secret(CODE_PREFIX)
    McpConfirmation.objects.create(
        code_hash=hash_secret(raw),
        connection=connection,
        tool=tool_name,
        arguments_hash=arguments_hash(arguments),
        expires_at=timezone.now() + CONFIRMATION_TTL,
    )
    return raw, int(CONFIRMATION_TTL.total_seconds())


def consume_confirmation(connection, tool_name: str, arguments: dict, raw_code: str) -> None:
    """Burn the code, or raise ``ToolError`` when it is unknown, used, expired or was issued for another call."""
    confirmation = McpConfirmation.objects.filter(code_hash=hash_secret(str(raw_code))).first()
    if confirmation is None or confirmation.connection_id != connection.pk or confirmation.tool != tool_name:
        raise ToolError("That confirmation code is not valid for this call. Call again without it to get a new one.")
    now = timezone.now()
    claimed = McpConfirmation.objects.filter(pk=confirmation.pk, used_at__isnull=True, expires_at__gt=now).update(
        used_at=now
    )
    if not claimed:
        raise ToolError("That confirmation code was already used or has expired. Call again without it for a new one.")
    if confirmation.arguments_hash != arguments_hash(arguments):
        raise ToolError(
            "The arguments differ from the ones the confirmation code was issued for. Call again without the code to "
            "preview the new arguments."
        )
