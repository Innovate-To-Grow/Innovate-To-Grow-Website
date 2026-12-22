"""Fixtures for every non-generic form adapter, including singleton and provider configuration."""

from apps.authn.models import Member
from apps.core.models import AWSCredentialConfig, GmailAccessAccount, GoogleCredentialConfig, SMTPProviderConfig
from apps.dynamic_forms.tests.admin.support.factories import respond
from apps.dynamic_forms.tests.helpers import make_published_form
from apps.helpdesk.services.tickets.numbering import create_ticket
from apps.mail.models import SmsConfig


def cases():
    person = Member.objects.create_user(first_name="Casey", last_name="Garcia")
    member = str(person.pk)
    return {
        "authn.ContactEmail": (
            {"member": member, "email_address": "casey@example.org", "email_type": "primary", "verified": True},
            {"subscribe": False},
        ),
        "authn.ContactPhone": ({"member": member, "phone_number": "2025550100", "region": "1-US"}, {"subscribe": True}),
        "authn.RSAKeypair": ({"name": "Test sign-in", "is_active": False}, {"name": "Renamed"}),
        "authn.AdminInvitation": ({"email": "Invitee@example.org", "role": "admin"}, None),
        "authn.MemberSheetSyncConfig": ({"is_enabled": False, "auto_sync_enabled": False}, {"worksheet_gid": "1234"}),
        "projects.PastProjectsSheetConfig": (
            {
                "name": "Historic records",
                "is_active": False,
                "sheet_id": "test-projects-123456789",
                "auto_sync_enabled": False,
            },
            {"name": "Archives"},
        ),
        "mail.SmsOptOut": ({"phone_number": "+12095550193", "note": "Test"}, None),
        "helpdesk.HelpdeskSettings": ({"enabled": False}, {"sla_warning_percent": 78}),
        "helpdesk.ResponseTemplate": ({"name": "Thanks", "body": "Thank you."}, {"name": "Thank-you note"}),
        "helpdesk.TicketCategory": ({"name": "Compliments"}, {"name": "Feedback"}),
        "helpdesk.SLATarget": (
            {"priority": "normal", "response_minutes": 90, "resolution_minutes": 300},
            {"resolution_minutes": 360},
        ),
        "dynamic_forms.DynamicForm": ({"title": "Registration", "slug": "paired-form"}, {"description": "Feedback"}),
        "system_intelligence.SystemIntelligenceConfig": (
            {"name": "Draft settings", "is_active": False},
            {"public_assistant_max_response_tokens": 512},
        ),
        "system_intelligence.LLMProviderConfig": (
            {"name": "Offline", "preset": "bedrock", "is_enabled": False},
            {"request_timeout_seconds": 33},
        ),
        "core.GmailApiProviderConfig": (
            {"name": "Campus", "is_active": False, "credential_mail": "send"},
            {"name": "Campus mail"},
        ),
        "core.MicrosoftGraphProviderConfig": (
            {
                "name": "Local",
                "is_active": False,
                "tenant_id": "14d6a350-16be-4bf0-bebf-cb13e4b42955",
                "client_id": "29a800d8-f3d1-4b51-97b7-bd9c54742ab2",
            },
            {"name": "Local Graph"},
        ),
        "core.SendVerificationConfig": ({"name": "Local", "is_active": False, "mode": "observe"}, {"name": "Updated"}),
    }


def changes(owner):
    form, version = make_published_form(owner=owner)
    response = respond(form, version, {"q_title": "Demo"})
    ticket = create_ticket(subject="Example", requester_email="requester@example.org")
    return [
        (response, {"internal_notes": "Received"}),
        (ticket, {"status": "open"}),
        (SmsConfig.load(), {"footer_text": "Reply STOP to unsubscribe."}),
        (AWSCredentialConfig.objects.create(name="SES", is_active=False), {"name": "New SES"}),
        (GoogleCredentialConfig.objects.create(name="GCP", is_active=False), {"name": "New GCP"}),
        (GmailAccessAccount.objects.create(name="Inbox", is_active=False), {"name": "New inbox"}),
        (SMTPProviderConfig.objects.create(name="SMTP", is_active=False, host="localhost"), {"timeout": 11}),
    ]
