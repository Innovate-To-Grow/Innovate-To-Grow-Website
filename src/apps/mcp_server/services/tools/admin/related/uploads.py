"""Only pass actual uploads to a reviewed admin file field. Never accept a storage key or fetch a URL."""

import base64
import binascii
import mimetypes

from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.utils import validate_file_name
from django.utils.datastructures import MultiValueDict

from ...core import ToolError

UPLOAD_FIELDS = {"cms.cmsasset": {"file"}, "authn.member": {"profile_image"}}
MAX_BYTES = 700 * 1024
UPLOAD_FORMAT = "Upload as {filename, content_base64}, up to 700 KiB, subject to Admin validation."


def is_upload(model, name):
    return name in UPLOAD_FIELDS.get(model._meta.label_lower, ())


def upload(value):
    if not isinstance(value, dict) or set(value) != {"filename", "content_base64"}:
        raise ToolError(UPLOAD_FORMAT)
    name, encoded = value["filename"], value["content_base64"]
    if not isinstance(name, str) or not name or len(name) > 200 or any(c in name for c in "/\\:\r\n\x00"):
        raise ToolError("Give just a file name, without a path.")
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_BYTES + 2) // 3):
        raise ToolError(UPLOAD_FORMAT)
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ToolError(UPLOAD_FORMAT) from exc
    if not 0 < len(content) <= MAX_BYTES:
        raise ToolError(UPLOAD_FORMAT)
    return SimpleUploadedFile(
        validate_file_name(name), content, mimetypes.guess_type(name)[0] or "application/octet-stream"
    )


def split_uploads(model, form, values):
    files = MultiValueDict()
    clear = {}
    ordinary = {}
    for name, value in values.items():
        if is_upload(model, name) and isinstance(form.fields[name].widget, forms.FileInput):
            if value is None and not form.fields[name].required:
                clear[f"{name}-clear"] = "on"
            else:
                files[name] = upload(value)
        else:
            ordinary[name] = value
    return files, ordinary, clear
