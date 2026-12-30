"""One small valid input for each real generic add/change form and each deletion-only model."""

from django.utils import timezone

from apps.authn.models import MemberSheetSyncLog
from apps.cms.app_routes import EMBEDDABLE_APP_ROUTES
from apps.cms.models import CustomCssRevision, NewsFeedSource, NewsSyncLog, PageView, SiteSettings
from apps.event.models import (
    CheckIn,
    CheckInRecord,
    CurrentProject,
    CurrentProjectSchedule,
    RegistrationSheetSyncLog,
    ScheduleSyncLog,
)
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.mail.models import EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.projects.models import PastProjectShare, PastProjectsSheetConfig, PastProjectSyncLog

from .. import make_semester
from ..workflows import file


def form_cases():
    event = make_event()
    ticket = make_ticket(event)
    member = make_member()
    return {
        "authn.Member": ({"first_name": "Carmen", "last_name": "Garcia"}, {"title": "Professor"}),
        "cms.AppPageContent": ({"route": "/news", "title": "Press"}, {"intro": "Stories"}),
        "cms.EventArchive": ({"year": 2032, "season": 1, "title": "Expo"}, {"title": "Open House"}),
        "cms.CMSAsset": ({"name": "Syllabus", "file": file("demo.pdf", b"%PDF-1.4\n%%EOF")}, {"name": "Handout"}),
        "cms.CMSEmbedAllowedHost": ({"hostname": "example.org"}, {"description": "Partner"}),
        "cms.CMSEmbedWidget": (
            {"widget_type": "app_route", "app_route": EMBEDDABLE_APP_ROUTES[0]["url"], "slug": "parity-embed"},
            {"admin_label": "Parity embed"},
        ),
        "cms.FooterContent": ({"slug": "parity-footer", "name": "First footer"}, {"name": "New footer"}),
        "cms.HeaderLink": ({"label": "Initial", "url": "https://example.org/"}, {"label": "Programs"}),
        "cms.Menu": ({"name": "parity_menu", "items": [{"title": "Home", "url": "/"}]}, {"description": "Testing"}),
        "cms.NewsArticle": (
            {"title": "Showcase", "source_url": "https://example.org/article", "published_at": "2026-09-01T10:00:00"},
            {"title": "Revised"},
        ),
        "cms.NewsFeedSource": ({"name": "Campus", "feed_url": "https://example.org/feed.xml"}, {"name": "Our campus"}),
        "cms.RouteRedirect": ({"source_path": "/parity-old", "destination_path": "/schedule"}, {"notes": "Moved"}),
        "cms.SiteSettings": ({"custom_css": ".banner { color: red; }"}, {"custom_css": ".banner { color: blue; }"}),
        "cms.Sponsor": ({"name": "Local Company"}, {"website": "https://example.org/"}),
        "core.SiteMaintenanceControl": ({"message": "Scheduled update"}, {"message": "Updating the site"}),
        "event.CheckIn": ({"event": str(event.pk), "name": "North"}, {"name": "South"}),
        "event.CurrentProjectSchedule": ({"name": "Sample schedule", "is_active": False}, {"location": "Lab 2"}),
        "event.Event": (
            {
                "name": "Expo",
                "slug": "parity-expo",
                "date": "2029-10-01",
                "end_date": "2029-10-02",
                "location": "Gym",
                "description": "Annual expo",
            },
            {"location": "Campus"},
        ),
        "event.EventRegistration": (
            {"member": str(member.pk), "event": str(event.pk), "ticket": str(ticket.pk)},
            {"ticket": str(make_ticket(event, "Community").pk)},
        ),
        "mail.EmailCampaign": ({"subject": "News", "body": "We are open"}, {"subject": "More news"}),
        "mail.SmsCampaign": ({"message": "Welcome"}, {"message": "Doors open at 9"}),
        "projects.Project": (
            {"semester": str(make_semester(2024).pk), "project_title": "Prototype"},
            {"team_name": "Water"},
        ),
        "projects.Semester": ({"year": 2028, "season": 1}, {"year": 2029}),
    }


def change_only():
    schedule = CurrentProjectSchedule.objects.create(is_active=False)
    project = CurrentProject.objects.create(schedule=schedule, project_title="Water", team_number="001")
    return [(project, {"project_title": "Water safety"})]


def view_only():
    settings = SiteSettings.load()
    schedule = CurrentProjectSchedule.objects.create(is_active=False)
    sheet = PastProjectsSheetConfig.objects.create(name="History", is_active=False)
    return [
        CustomCssRevision.objects.create(site_settings=settings, css=".demo { color: navy }"),
        PageView.objects.create(path="/projects"),
        MemberSheetSyncLog.objects.create(sync_type="full", status="success"),
        ScheduleSyncLog.objects.create(config=schedule, sync_type="manual", status="success"),
        PastProjectSyncLog.objects.create(config=sheet, sync_type="manual", status="success"),
    ]


def deletion_only(owner):
    event = make_event()
    reg = make_registration(make_member(), event, make_ticket(event))
    station = CheckIn.objects.create(event=event, name="North")
    feed = NewsFeedSource.objects.create(name="Example", feed_url="https://example.org/rss")
    email = EmailCampaign.objects.create(subject="First", body="Welcome")
    sms = SmsCampaign.objects.create(message="Welcome")
    return [
        NewsSyncLog.objects.create(feed_source=feed, started_at=timezone.now()),
        CheckInRecord.objects.create(check_in=station, registration=reg, scanned_by=owner),
        RegistrationSheetSyncLog.objects.create(event=event, sync_type="manual", status="success"),
        RecipientLog.objects.create(campaign=email, email_address="receiver@example.org"),
        SmsRecipientLog.objects.create(campaign=sms, phone_number="+12095550100"),
        PastProjectShare.objects.create(created_by=owner, name="Temporary"),
    ]
