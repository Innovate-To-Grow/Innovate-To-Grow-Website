"""Campaign admin forms."""

from django import forms
from unfold.widgets import (
    UnfoldAdminRadioSelectWidget,
    UnfoldAdminSelectWidget,
    UnfoldAdminTextareaWidget,
)

from apps.event.models import Ticket
from apps.mail.models import EmailCampaign
from apps.mail.models.email.campaign_options import ALL_AUDIENCE_CHOICES, EXCLUDE_AUDIENCE_CHOICES
from apps.mail.redirects import DEFAULT_LOGIN_REDIRECT_PATH, get_login_redirect_choices
from apps.mail.services.campaign.content.preview import HTML_MARKER, split_html_marker

from .widgets import BODY_FORMAT_CHOICES, ManualEmailsWidget, PersonalizationTextInput, TicketSelectWidget

RETRY_AUDIENCE_FIELDS = (
    "audience_type",
    "event",
    "ticket",
    "selected_members",
    "member_email_scope",
    "manual_emails",
    "exclude_audience_type",
    "exclude_event",
    "exclude_ticket",
    "exclude_members",
    "exclude_member_email_scope",
)
SENT_CAMPAIGN_FIELDS = (
    "subject",
    "login_redirect_path",
    # Reusable links are read at login time, so that field remains an emergency kill switch after sending.
    "login_link_validity_days",
    "include_unsubscribe_header",
    "body_format",
    "body",
) + RETRY_AUDIENCE_FIELDS


class EmailCampaignForm(forms.ModelForm):
    ticket = forms.ModelChoiceField(
        queryset=Ticket.objects.select_related("event").order_by("event__name", "order", "name"),
        required=False,
        label="Ticket type",
        widget=TicketSelectWidget,
    )
    exclude_ticket = forms.ModelChoiceField(
        queryset=Ticket.objects.select_related("event").order_by("event__name", "order", "name"),
        required=False,
        label="Exclude ticket type",
        widget=TicketSelectWidget(event_field="exclude_event"),
    )
    # Not a model field: the chosen format is stored as the HTML_MARKER prefix of ``body`` (see __init__/save).
    # Required, so a submission that somehow carries no choice cannot silently turn an HTML body into plain text.
    body_format = forms.ChoiceField(
        choices=BODY_FORMAT_CHOICES,
        initial="plain",
        label="Email format",
        widget=UnfoldAdminRadioSelectWidget,
    )
    login_redirect_path = forms.ChoiceField(
        choices=(),
        initial=DEFAULT_LOGIN_REDIRECT_PATH,
        label="Post-login destination",
        help_text="Choose the internal page recipients should see after using {{login_link}}.",
        widget=UnfoldAdminSelectWidget,
    )

    class Meta:
        model = EmailCampaign
        fields = "__all__"
        widgets = {
            "subject": PersonalizationTextInput,
            "manual_emails": ManualEmailsWidget,
            "body": UnfoldAdminTextareaWidget,
            "audience_type": UnfoldAdminSelectWidget,
            "event": UnfoldAdminSelectWidget,
            "member_email_scope": UnfoldAdminSelectWidget,
            "exclude_audience_type": UnfoldAdminSelectWidget,
            "exclude_event": UnfoldAdminSelectWidget,
            "exclude_member_email_scope": UnfoldAdminSelectWidget,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "audience_type" in self.fields:
            self.fields["audience_type"].choices = ALL_AUDIENCE_CHOICES
        if "exclude_audience_type" in self.fields:
            self.fields["exclude_audience_type"].choices = EXCLUDE_AUDIENCE_CHOICES
        self.fields.pop("exclude_ticket_id", None)

        current_path = self.initial.get("login_redirect_path") or getattr(self.instance, "login_redirect_path", None)
        if "login_redirect_path" in self.fields:
            self.fields["login_redirect_path"].choices = get_login_redirect_choices(current_path=current_path)

        if self.instance and self.instance.pk and self.instance.status != "draft":
            self._disable_sent_campaign_fields()
        if self.instance and self.instance.pk and self.instance.retry_source_campaign_id:
            self._disable_retry_audience_fields()

        if self.instance and self.instance.pk and self.instance.audience_type == "ticket_type":
            self._restore_ticket_initial()
        if self.instance and self.instance.pk and self.instance.exclude_audience_type == "ticket_type":
            self._restore_exclude_ticket_initial()

        # The editor shows the body without its storage marker and the format radio that the marker stands for.
        body_val = self.initial.get("body") or (self.instance.body if self.instance and self.instance.pk else "")
        is_html, body_text = split_html_marker(body_val)
        self.initial["body_format"] = "html" if is_html else "plain"
        self.initial["body"] = body_text

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("audience_type") == "ticket_type":
            self._clean_ticket_type(cleaned)

        exclude_type = (cleaned.get("exclude_audience_type") or "").strip()
        if exclude_type == "ticket_type":
            self._clean_exclude_ticket_type(cleaned)
        elif "exclude_audience_type" in self.fields:
            # Only reset when the exclusion is part of this form; a locked campaign keeps its stored ticket.
            cleaned["exclude_ticket_id"] = ""
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        if instance.audience_type == "ticket_type":
            ticket = self.cleaned_data.get("ticket")
            if ticket:
                instance.manual_emails = str(ticket.pk)

        exclude_type = (instance.exclude_audience_type or "").strip()
        if "exclude_audience_type" not in self.fields:
            pass  # read-only on this form (sent campaign): the stored exclusion is not ours to rewrite
        elif not exclude_type:
            instance.exclude_event_id = None
            instance.exclude_ticket_id = ""
        else:
            instance.exclude_ticket_id = (self.cleaned_data.get("exclude_ticket_id") or "").strip()

        # The radio is the only source of the format: a marker pasted into the editor (old "Copy HTML" output
        # carried it) is dropped, line endings from the browser's textarea are normalised, and an HTML body is
        # stored behind exactly one marker.
        body_text = split_html_marker(instance.body)[1].replace("\r\n", "\n").replace("\r", "\n")
        instance.body = HTML_MARKER + body_text if self.cleaned_data.get("body_format") == "html" else body_text

        if commit:
            instance.save()
            self.save_m2m()
        return instance

    def _disable_sent_campaign_fields(self):
        self._disable_fields(SENT_CAMPAIGN_FIELDS)

    def _disable_retry_audience_fields(self):
        """The message stays editable, but retry provenance makes every audience control immutable."""
        self._disable_fields(RETRY_AUDIENCE_FIELDS)

    def _disable_fields(self, names):
        for name in names:
            if name in self.fields:
                self.fields[name].disabled = True

    def _restore_ticket_initial(self):
        ticket_id = self.instance.manual_emails.strip()
        if ticket_id:
            try:
                self.initial["ticket"] = Ticket.objects.get(pk=ticket_id).pk
            except Ticket.DoesNotExist:
                pass

    def _restore_exclude_ticket_initial(self):
        ticket_id = self.instance.exclude_ticket_id.strip()
        if ticket_id:
            try:
                self.initial["exclude_ticket"] = Ticket.objects.get(pk=ticket_id).pk
            except Ticket.DoesNotExist:
                pass

    def _clean_ticket_type(self, cleaned):
        ticket = cleaned.get("ticket")
        if not ticket:
            self.add_error("ticket", "A ticket type must be selected.")
            return
        event = cleaned.get("event")
        if event and ticket.event_id != event.pk:
            self.add_error("ticket", "Selected ticket does not belong to the selected event.")
        cleaned["manual_emails"] = str(ticket.pk)

    def _clean_exclude_ticket_type(self, cleaned):
        exclude_ticket = cleaned.get("exclude_ticket")
        if not exclude_ticket:
            self.add_error("exclude_ticket", "A ticket type must be selected for ticket exclusion.")
            return
        exclude_event = cleaned.get("exclude_event")
        if exclude_event and exclude_ticket.event_id != exclude_event.pk:
            self.add_error("exclude_ticket", "Selected ticket does not belong to the exclusion event.")
        cleaned["exclude_ticket_id"] = str(exclude_ticket.pk)
