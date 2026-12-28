"""``query`` searches only fields MCP may read: a hidden search field must not become a substring oracle."""

from unittest import mock

from django.contrib import admin
from django.test import RequestFactory, SimpleTestCase

from apps.cms.models import CMSAsset, CMSEmbedWidget, CMSPage, PageView
from apps.mcp_server.services.tools.admin.records.search_fields import safe_search_admin, safe_search_fields
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Project, Semester
from apps.system_intelligence.models import AssistantConversationLog

from ..support import AdminToolTestCase, make_project, make_semester


class SearchHiddenFieldsTests(AdminToolTestCase):
    access_level = "read"

    def test_denied_search_fields_are_not_searched_or_described(self):
        PageView.objects.create(path="/about", session_key="abc123secret")
        data = self.ok("search_records", {"model": "cms.PageView", "query": "abc123"})
        self.assertEqual(data["count"], 0)
        self.assertEqual(self.ok("search_records", {"model": "cms.PageView", "query": "/about"})["count"], 1)
        described = self.ok("describe_model", {"model": "cms.PageView"})["search_fields"]
        self.assertNotIn("session_key", described)
        self.assertIn("path", described)

    def test_only_hidden_search_fields_refuse_the_query(self):
        with mock.patch.object(SemesterAdmin, "get_search_fields", return_value=("password",)):
            message = self.fails("search_records", {"model": "projects.Semester", "query": "x"})
        self.assertIn("hidden over MCP", message)

    def test_cms_asset_file_path_and_permitted_embed_page_terms(self):
        asset = CMSAsset.objects.create(name="Example", file="cms/assets/fixture/private-filename.pdf")
        found = self.ok("search_records", {"model": "cms.CMSAsset", "query": "private-filename"})
        self.assertEqual([row["pk"] for row in found["results"]], [str(asset.pk)])
        self.assertNotIn("file", found["results"][0])
        self.assertEqual(found["results"][0]["public_url"], asset.public_url)

        page = CMSPage.objects.create(title="Fixture atlas", route="/fixture-avenue", slug="map-fixture")
        widget = CMSEmbedWidget.objects.create(slug="fixture-widget", page=page, widget_type="blocks")
        model = {"model": "cms.CMSEmbedWidget"}
        for term in (page.title, page.route):
            found = self.ok("search_records", {**model, "query": term})
            self.assertEqual([row["pk"] for row in found["results"]], [str(widget.pk)])
        with mock.patch.object(admin.site._registry[CMSPage], "has_view_permission", return_value=False):
            found = self.ok("search_records", {**model, "query": page.title})
            self.assertEqual(found["count"], 0)
            self.assertNotIn("page__title", self.ok("describe_model", model)["search_fields"])

    def test_overridden_get_search_fields_is_narrowed(self):
        semester = make_semester(2025, 2)
        make_project(semester, "Drones", organization="Acme")
        with mock.patch.object(
            admin.site._registry[Project].__class__,
            "get_search_fields",
            lambda self, request: ("organization", "secret_note"),
        ):
            data = self.ok("search_records", {"model": "projects.Project", "query": "acme"})
            described = self.ok("describe_model", {"model": "projects.Project"})["search_fields"]
        self.assertEqual(data["count"], 1)
        self.assertEqual(described, ["organization"])


class SafeSearchFieldsUnitTests(SimpleTestCase):
    def fields(self, model, entries):
        model_admin = mock.Mock(get_search_fields=mock.Mock(return_value=entries))
        return safe_search_fields(model, model_admin, RequestFactory().get("/"))

    def test_each_hop_is_checked(self):
        entries = [
            "^project_title",
            "=semester__year",
            "semester__pk",
            "organization__iexact",
            "nope",
            "semester__nope",
            "semester__password",
            "secret_token",
        ]
        self.assertEqual(
            self.fields(Project, entries),
            ["^project_title", "=semester__year", "semester__pk", "organization__iexact"],
        )
        self.assertEqual(self.fields(Semester, ["pk", "projects__project_title"]), ["pk", "projects__project_title"])
        self.assertEqual(self.fields(PageView, ["member__password", "member__first_name"]), ["member__first_name"])

    def test_generic_relations_and_hidden_fields_are_dropped(self):
        with mock.patch.object(
            Project._meta, "get_field", return_value=mock.Mock(is_relation=True, related_model=None)
        ):
            self.assertEqual(self.fields(Project, ["thing__name"]), [])
        self.assertEqual(self.fields(PageView, ["session_key"]), [])
        self.assertEqual(self.fields(CMSEmbedWidget, ["page__route", "slug"]), ["slug"])  # CMSPage is hidden

    def test_assistant_log_hides_session_ip_hash_and_messages(self):
        # D-7 keeps the logs from MCP as a whole; the narrowing would still drop the hidden values and the chats.
        entries = ["session_id", "ip_hash", "messages__prompt", "user__first_name", "source"]
        self.assertEqual(self.fields(AssistantConversationLog, entries), ["user__first_name", "source"])

    def test_the_copy_searches_only_the_safe_fields(self):
        original = admin.site._registry[Project]
        clone = safe_search_admin(original, ["organization"])
        self.assertEqual(clone.get_search_fields(None), ("organization",))
        self.assertEqual(clone.search_fields, ("organization",))
        self.assertIsNot(clone, original)
        self.assertNotEqual(original.search_fields, ("organization",))
