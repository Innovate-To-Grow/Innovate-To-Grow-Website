"""Generate public registration artwork and the member import template using the Admin generators."""

import base64

from django.urls import reverse

from apps.authn.services.members.import_ import generate_template_excel
from apps.mail.services.sms.links.register_link import QR_KINDS, register_qr, register_url

from ...oauth.urls import issuer
from ...tools.core import PermissionDeniedError, ToolError
from ..framework.registry import Plan, register_operation


def asset(content, filename, path, **extra):
    return Plan(
        {
            "filename": filename,
            "content_base64": base64.b64encode(content).decode("ascii"),
            "admin_url": issuer() + path,
            **extra,
        }
    )


@register_operation(
    "members.template",
    "Generate the Excel template for importing members.",
    "authn.Member",
    permission="view",
    read=True,
    routes=("authn_member_import_template",),
)
def template(inv):
    return asset(
        generate_template_excel(), "member_import_template.xlsx", reverse("admin:authn_member_import_template")
    )


@register_operation(
    "sms.register_qr",
    "Generate the registration QR code as SVG or PNG.",
    "mail.SmsConfig",
    permission="view",
    read=True,
    routes=("mail_smsconfig_register_qr",),
    fields={"kind": {"enum": sorted(QR_KINDS)}},
)
def qr(inv):
    if not inv.ma.has_view_permission(inv.request):
        raise PermissionDeniedError("I2G Admin does not allow you to download the QR code.")
    kind = inv.params["kind"]
    try:
        content = register_qr(kind)
    except ValueError as exc:
        raise ToolError("Set FRONTEND_URL before generating a registration QR code.") from exc
    path = reverse("admin:mail_smsconfig_register_qr", args=[kind]) + "?download=1"
    return asset(content, f"i2g-register-qr.{kind}", path, register_url=register_url())
