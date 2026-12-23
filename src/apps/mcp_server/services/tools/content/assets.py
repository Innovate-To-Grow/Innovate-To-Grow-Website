"""D-4: ``cms_upload_asset``, a CMS asset uploaded as base64 (MCP carries no files). The file passes the model's own
validation, as an upload in I2G Admin or the page editor does: the extension allowlist, the content checked against
the extension (magic bytes, Office archives, UTF-8 text) and the SVG hazard scan. MCP's cap is lower than the
admin's 20 MB: 5 MB by default, ``settings.MCP_ASSET_UPLOAD_MAX_BYTES`` to change it (never above the admin's). The
tool fetches nothing from a URL. A rollback deletes the asset record; its stored file stays in media storage, as
after a delete in I2G Admin.
"""

import base64
import binascii
import hashlib
import os
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

from apps.cms.models import CMSAsset
from apps.cms.models.media import IMAGE_ASSET_EXTENSIONS, MAX_ASSET_UPLOAD_BYTES
from apps.cms.services.pages.assets import prepare_asset

from ..admin.bridge.serialize import admin_url
from ..core import WRITE, Tool, ToolError, register
from ..core.admin_request import build_admin_request, collected_messages, model_admin_for, require_permission
from ..core.approvals import TOOL_NOTE

UPLOAD_TOOL = "cms_upload_asset"
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DATA_URL_PREFIX = re.compile(r"^data:[\w.+-]+/[\w.+-]+;base64,", re.IGNORECASE)
WHITESPACE = re.compile(r"\s+")
STORED_FILE_NOTE = "A rollback deletes the asset record; its uploaded file stays in media storage."


def max_upload_bytes() -> int:
    configured = getattr(settings, "MCP_ASSET_UPLOAD_MAX_BYTES", None) or DEFAULT_MAX_BYTES
    return max(1, min(int(configured), MAX_ASSET_UPLOAD_BYTES))


def max_upload_body_bytes() -> int:
    """The largest ``/mcp`` request an upload call may send: its file as base64 and the call around it."""
    return -(-max_upload_bytes() // 3) * 4 + 64 * 1024


def _prepare(ctx, arguments):
    model_admin = model_admin_for(CMSAsset)
    request = build_admin_request(ctx, method="POST")
    require_permission(model_admin, request, "add")
    filename = _filename(arguments.get("filename"))
    content = _decode(arguments.get("content_base64"))
    try:
        asset = prepare_asset(ContentFile(content, name=filename), str(arguments.get("name") or ""))
    except ValidationError as exc:
        raise ToolError("I2G Admin refused the file: " + " ".join(exc.messages)) from exc
    return model_admin, request, asset, content


def preview_upload(ctx, arguments):
    _, _, asset, content = _prepare(ctx, arguments)
    return {
        "filename": asset.file.name,
        "name": asset.name,
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "warning": "This file will be available at a public URL. " + STORED_FILE_NOTE,
    }


def upload_asset(ctx, arguments: dict) -> dict:
    model_admin, request, asset, content = _prepare(ctx, arguments)
    asset.save()
    model_admin.log_addition(request, asset, "Uploaded over MCP.")
    pending = ctx.begin_change("create", CMSAsset._meta.label, [], object_pk=asset.pk, object_repr=asset)
    ctx.finish_change(pending, [asset])
    ctx.note_side_effect(STORED_FILE_NOTE)
    extension = os.path.splitext(asset.file.name)[1].lstrip(".").lower()
    return {
        "id": str(asset.pk),
        "name": asset.name,
        "public_url": asset.public_url,
        "extension": extension,
        "is_image": extension in IMAGE_ASSET_EXTENSIONS,
        "size": len(content),
        "admin_url": admin_url(asset),
        "messages": collected_messages(request),
    }


def _filename(value) -> str:
    name = os.path.basename(str(value or "").replace("\\", "/")).strip()
    if not name or "." not in name.strip("."):
        raise ToolError("Give 'filename' with its extension, e.g. 'logo.png': the extension decides the file type.")
    return name[-200:]


def _decode(value) -> bytes:
    if not isinstance(value, str) or not value:
        raise ToolError("Give the file's bytes as base64 in 'content_base64'.")
    if len(value) > max_upload_body_bytes():
        raise ToolError(_too_large())
    text = WHITESPACE.sub("", DATA_URL_PREFIX.sub("", value, count=1))
    try:
        content = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ToolError("'content_base64' is not valid base64.") from exc
    if not content:
        raise ToolError("The file is empty.")
    if len(content) > max_upload_bytes():
        raise ToolError(_too_large(len(content)))
    return content


def _too_large(size: int | None = None) -> str:
    cap = f"{max_upload_bytes() / (1024 * 1024):g} MB"
    found = f"The file has {size:,} bytes; " if size else "The file is too large; "
    return f"{found}an upload over MCP takes at most {cap}. Upload larger files (up to 20 MB) in I2G Admin."


register(
    Tool(
        name=UPLOAD_TOOL,
        title="Upload a CMS asset",
        description=(
            "Upload an image or document to the CMS assets as base64 (at most 5 MB unless the site sets another "
            "cap), for a page block or a sponsor logo. 'filename' needs the extension (png, jpg, jpeg, gif, webp, "
            "svg, pdf, doc, docx, xls, xlsx, ppt, pptx, csv or txt): the content must match it, and an SVG must be "
            "free of scripts and external references, as in I2G Admin. The result has the asset's id and public_url."
            + TOOL_NOTE
        ),
        handler=upload_asset,
        input_schema={
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "The file's name with its extension, e.g. logo.png."},
                "content_base64": {"type": "string", "description": "The file's bytes, base64-encoded."},
                "name": {"type": "string", "maxLength": 200, "description": "The asset's name (default: filename)."},
            },
            "required": ["filename", "content_base64"],
        },
        access=WRITE,
        always_review=True,
        preview=preview_upload,
        approval_reason="Places a publicly accessible file in media storage. A rollback cannot remove the file.",
        side_effects=STORED_FILE_NOTE,
        destructive=False,
    )
)
