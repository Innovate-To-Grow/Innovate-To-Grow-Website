"""Campaign preview views."""

from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from unfold.decorators import action

from apps.core.utils.json_helpers import safe_json
from apps.mail.models import EmailCampaign
from apps.mail.services.campaign.content.personalize import personalize
from apps.mail.services.campaign.content.preview import (
    HTML_MARKER,
    SAMPLE_CONTEXT,
    build_email_render_context,
    split_html_marker,
)

from . import services as campaign_api
from .lookup import get_campaign_or_404

_PREVIEW_CSP = (
    "sandbox; default-src 'none'; img-src 'self' data: https:; "
    "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
)


class CampaignPreviewMixin:
    @action(description="Preview Email", url_path="preview-email", icon="visibility")
    def preview_email_action(self, request, object_id):
        return HttpResponseRedirect(reverse("admin:mail_emailcampaign_send_preview", args=[object_id]))

    @action(description="Preview Recipients", url_path="preview-recipients", icon="group")
    def preview_recipients_action(self, request, object_id):
        return HttpResponseRedirect(reverse("admin:mail_emailcampaign_preview_recipients", args=[object_id]))

    def preview_recipients_view(self, request, object_id):
        # A plain Admin check, in case the URL is ever mounted without ``admin_view``.
        if not self.has_view_permission(request):
            raise PermissionDenied("You do not have permission to view this campaign's recipients.")
        obj = get_campaign_or_404(EmailCampaign, object_id)
        recipients = campaign_api.get_recipients(obj)
        skipped = getattr(recipients, "skipped", [])
        context = {
            **self.admin_site.each_context(request),
            "title": f"Preview Recipients - {obj.name}",
            "campaign": obj,
            "recipients": recipients,
            "skipped": skipped,
            "skipped_count": len(skipped),
            "back_url": reverse("admin:mail_emailcampaign_change", args=[object_id]),
        }
        return TemplateResponse(request, "admin/mail/emailcampaign_send/preview_recipients.html", context)

    def send_campaign_preview_view(self, request, object_id):
        """Show email preview and step 1 of send flow for drafts."""
        if not self.has_view_permission(request):
            raise PermissionDenied("You do not have permission to preview this campaign.")
        obj = get_campaign_or_404(EmailCampaign, object_id)
        change_url = reverse("admin:mail_emailcampaign_change", args=[object_id])

        recipients = campaign_api.get_recipients(obj)
        preview = campaign_api.render_preview(obj)
        is_draft = obj.status == "draft"

        context = {
            **self.admin_site.each_context(request),
            "title": f"Preview Email - {obj.name}",
            "campaign": obj,
            "recipient_count": len(recipients),
            "skipped_count": len(getattr(recipients, "skipped", [])),
            "preview_html_json": safe_json(preview["html"]),
            "confirm_url": reverse("admin:mail_emailcampaign_send_confirm", args=[object_id]) if is_draft else None,
            "cancel_url": change_url,
        }
        return TemplateResponse(request, "admin/mail/emailcampaign_send/send_preview.html", context)

    def inline_preview_view(self, request):
        """Render email preview from POST data."""
        if not self.has_view_permission(request):
            raise PermissionDenied("You do not have permission to preview campaign content.")
        if request.method != "POST":
            return HttpResponseRedirect(reverse("admin:mail_emailcampaign_changelist"))

        # As in the form's save(): the radio decides the format, a pasted marker does not.
        body = split_html_marker(request.POST.get("body", ""))[1]
        body_format = request.POST.get("body_format", "plain")
        include_unsubscribe = request.POST.get("include_unsubscribe_header") == "on"
        if body_format == "html":
            body = HTML_MARKER + body
        body_html = personalize(body, SAMPLE_CONTEXT)
        unsubscribe_url = "#unsubscribe-preview" if include_unsubscribe else ""
        response = TemplateResponse(
            request,
            "mail/email/campaign_wrapper.html",
            build_email_render_context(body_html, unsubscribe_url=unsubscribe_url),
        )
        # HTML campaigns intentionally support rich markup. Render the preview
        # in a unique-origin sandbox so author-provided scripts, forms, and
        # navigation cannot execute against the Django admin origin.
        response["Content-Security-Policy"] = _PREVIEW_CSP
        response["Referrer-Policy"] = "no-referrer"
        return response
