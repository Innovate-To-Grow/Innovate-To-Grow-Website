"""Writes submit the admin's whole form: fields the AI did not name keep their values, form-only options are guarded."""

from unittest import mock

from django import forms
from django.utils import timezone

from apps.cms.models import NewsArticle, SiteSettings
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.tools.admin.bridge import form_only
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Semester

from ..support import AdminToolTestCase, make_semester


class NoteForm(forms.ModelForm):
    """A declared non-model field the form fills in ``__init__`` and its ``clean`` relies on."""

    note = forms.CharField()

    class Meta:
        model = Semester
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["note"].initial = "kept"

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("note") not in ("kept", "changed"):
            raise forms.ValidationError("The note was lost.")
        return cleaned


class FullFormTests(AdminToolTestCase):
    access_level = "write"

    def test_site_settings_design_tokens_survive_another_field(self):
        settings = SiteSettings.load()
        tokens = settings.design_tokens
        tokens["colors"]["primary"] = "#123456"
        tokens["typography"]["font_size_h1"] = "3rem"
        settings.design_tokens = tokens
        settings.save()
        arguments = {"model": "cms.SiteSettings", "pk": str(settings.pk)}
        self.grant("full")  # site-wide CSS can hide any public content, so it needs an approval
        self.approved("update_record", {**arguments, "values": {"custom_css": "body { color: red; }"}})
        settings.refresh_from_db()
        self.assertEqual(settings.custom_css, "body { color: red; }")
        self.assertEqual(settings.design_tokens["colors"]["primary"], "#123456")
        self.assertEqual(settings.design_tokens["typography"]["font_size_h1"], "3rem")
        # The token fields are legitimate targets when the AI names them.
        self.ok("update_record", {**arguments, "values": {"token__colors__primary": "#abcdef"}})
        settings.refresh_from_db()
        self.assertEqual(settings.design_tokens["colors"]["primary"], "#abcdef")
        self.assertEqual(settings.custom_css, "body { color: red; }")
        call = McpCallLog.objects.filter(tool="update_record").latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.FULL)

    def test_untouched_split_datetime_is_resubmitted(self):
        when = timezone.now().replace(microsecond=0)
        article = NewsArticle.objects.create(
            source_guid="g", title="Old", source_url="https://e.com/a", published_at=when
        )
        self.ok("update_record", {"model": "cms.NewsArticle", "pk": str(article.pk), "values": {"title": "New"}})
        article.refresh_from_db()
        self.assertEqual((article.title, article.published_at), ("New", when))

    def test_form_only_field_set_in_init_reaches_clean_on_update_and_create(self):
        semester = make_semester(2025, 1, is_published=True)
        with (
            mock.patch.object(SemesterAdmin, "form", NoteForm),
            mock.patch.dict(form_only.ALLOWED_FORM_ONLY, {"projects.semester": {"note": ""}}),
        ):
            self.ok("update_record", {"model": "projects.Semester", "pk": str(semester.pk), "values": {"year": 2026}})
            created = self.ok("create_record", {"model": "projects.Semester", "values": {"year": 2030, "season": 1}})
        semester.refresh_from_db()
        self.assertEqual((semester.year, semester.season, semester.is_published), (2026, 1, True))
        self.assertTrue(Semester.objects.filter(pk=created["pk"], year=2030).exists())

    def test_allowed_side_effect_field_is_logged_partial(self):
        semester = make_semester(2025, 1)
        with (
            mock.patch.object(SemesterAdmin, "form", NoteForm),
            mock.patch.dict(form_only.ALLOWED_FORM_ONLY, {"projects.semester": {"note": "Emails the note."}}),
        ):
            values = {"note": "changed", "is_published": True}
            self.ok("update_record", {"model": "projects.Semester", "pk": str(semester.pk), "values": values})
        call = McpCallLog.objects.get(tool="update_record")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.PARTIAL)
        self.assertIn("Emails the note.", call.side_effects)

    def test_unlisted_form_only_field_is_refused_and_hidden(self):
        message = self.fails(
            "create_record", {"model": "event.EventRegistration", "values": {"send_ticket_email": True}}
        )
        self.assertIn("not a stored field", message)
        # The tool that sends the ticket is named (D-3), and no unrelated action is offered (F-04).
        self.assertIn("then use get_ticket_email_status and send_ticket_emails", message)
        self.assertNotIn("run_admin_action", message)
        self.assertNotIn("revoke_login_links_action", message)
        fields = {field["name"] for field in self.ok("describe_model", {"model": "event.EventRegistration"})["fields"]}
        self.assertNotIn("send_ticket_email", fields)
        self.assertIn("ticket", fields)
        message = self.fails("create_record", {"model": "event.EventRegistration", "values": {"nope": 1}})
        self.assertNotIn("send_ticket_email", message.split("Fields you can set:")[1])

    def test_a_form_only_field_no_tool_replaces_is_left_to_i2g_admin(self):
        semester = make_semester(2025, 1)
        with mock.patch.object(SemesterAdmin, "form", NoteForm):
            arguments = {"model": "projects.Semester", "pk": str(semester.pk), "values": {"note": "changed"}}
            message = self.fails("update_record", arguments)
        self.assertIn("no MCP tool does what it does", message)
        self.assertIn("save the record with it in I2G Admin", message)
