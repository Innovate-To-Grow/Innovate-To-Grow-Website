"""Short-lived download links for response attachments.

A link carries a timestamped signature over ``"<upload id>:<user id>"`` (salt ``dynamic_forms.attachment``) and is
valid for five minutes, for the Admin it was made for only. The response page makes fresh links each time it is
opened; the download view still re-checks every permission, so a link never grants more than the capability.
"""

from urllib.parse import urlencode

from django.core import signing
from django.urls import NoReverseMatch, reverse

SALT = "dynamic_forms.attachment"
MAX_AGE_SECONDS = 300
DOWNLOAD_NAME = "admin:dynamic_forms_dynamicformresponse_attachment"
EXPIRED = "This download link has expired. Open the response again to get a new link."
INVALID = "This download link is not valid for you."


def _signer():
    return signing.TimestampSigner(salt=SALT)


def sign_download(upload, user) -> str:
    return _signer().sign(f"{upload.pk}:{user.pk}")


def download_url(upload, user, *, inline: bool = False) -> str:
    try:
        base = reverse(DOWNLOAD_NAME, args=[upload.pk])
    except NoReverseMatch:
        return ""
    params = {"t": sign_download(upload, user)}
    if inline:
        params["inline"] = "1"
    return f"{base}?{urlencode(params)}"


def check_download(token, upload, user) -> str:
    """Why ``token`` does not open ``upload`` for ``user`` ("" when it does)."""
    if not isinstance(token, str) or not token or len(token) > 512:
        return INVALID
    try:
        value = _signer().unsign(token, max_age=MAX_AGE_SECONDS)
    except signing.SignatureExpired:
        return EXPIRED
    except signing.BadSignature:
        return INVALID
    return "" if value == f"{upload.pk}:{user.pk}" else INVALID
