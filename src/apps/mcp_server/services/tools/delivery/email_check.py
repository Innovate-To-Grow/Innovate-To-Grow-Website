"""D-9: ``send_test_email``, Notification Delivery's *Send Test Email* for one address only: the caller's own primary
email. It goes through the email sending method in use now, queued as a notification email on the background worker
(a delivery tool never starts a sender in the web process), at full access with the delivery opt-in, once an Admin
approved the call. The address is never typed in, so the tool cannot email anyone else."""

from apps.authn.services.email.send_email.notification_jobs import enqueue_notification_email
from apps.core.models import EmailServiceConfig
from apps.core.utils.access import user_can_access_app
from apps.mail.admin.settings.providers import provider_problem
from apps.mcp_server.models import McpJobLink

from ..core import APPROVAL_NOTE, FULL, PermissionDeniedError, Tool, ToolError, register
from ..jobs.links import link_job
from ..sheets.common import public_error
from .common import check_fields, require_jobs

SUBJECT = "Test Email — Innovate to Grow Admin"
TEMPLATE = "mcp_server/email/test_email.html"


def _checked(ctx, arguments: dict) -> tuple[str, str]:
    """``(address, provider label)`` once a test email may be queued now."""
    check_fields(arguments, ())
    require_jobs()
    if not user_can_access_app(ctx.user, "mail"):
        raise PermissionDeniedError("I2G Admin does not allow you to send test emails.")
    address = ctx.user.get_primary_email()
    if not address:
        raise ToolError("Your account has no primary email address to send the test email to.")
    config = EmailServiceConfig.load()
    label = config.get_provider_display()
    problem = provider_problem(config, config.provider)
    if problem:
        raise ToolError(f"Cannot send a test email through {label}: {public_error(problem)}")
    ctx.bind_state({"recipient": address, "provider": config.provider})
    return address, label


def masked(address: str) -> str:
    """Enough of an address to recognize it: "j…@example.com"."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}…@{domain}"


def preview_test_email(ctx, arguments: dict) -> dict:
    address, label = _checked(ctx, arguments)
    return {
        "action": "Send one test email to the requesting Admin's own primary address. Delivery cannot be undone.",
        "to": masked(address),
        "sending_method": label,
    }


def send_test_email(ctx, arguments: dict) -> dict:
    address, label = _checked(ctx, arguments)
    job, _created = enqueue_notification_email(
        recipient=address,
        subject=SUBJECT,
        template=TEMPLATE,
        context={"connection_name": ctx.connection.name, "provider": label},
        dedupe_key=f"mcp-test-email:{ctx.call.pk}",
    )
    link_job(ctx, job, McpJobLink.Action.QUEUED)
    ctx.note_side_effect("Queued a test email to the caller's primary address. Delivery cannot be undone.")
    return {
        "status": "queued",
        "job_id": str(job.pk),
        "to": masked(address),
        "sending_method": label,
        "next_step": "Check the inbox in a few minutes; get_email_monitoring_summary shows the send once it went out.",
    }


register(
    Tool(
        name="send_test_email",
        title="Send a test email to yourself",
        description=(
            "Send one test email to your own primary email address through the email sending method in use now, as "
            "Notification Delivery's Send Test Email does in I2G Admin. It takes no address: it can only email you. "
            "Delivery cannot be undone." + APPROVAL_NOTE
        ),
        approval_reason="Sends one test email to the requesting Admin's own primary address.",
        access=FULL,
        requires_delivery=True,
        side_effects="Queues one test email for external delivery.",
        preview=preview_test_email,
        handler=send_test_email,
        input_schema={"properties": {}},
    )
)
