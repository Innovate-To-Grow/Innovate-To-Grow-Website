"""The end-to-end flow's base: an owner Admin driving the real admin pages, a guest and a member driving the public
API, the CMS pages the form is placed on, and readers for the generated export archive.

Everything goes through real views and services: only the email delivery boundary is patched (``send_code``) and
files live in memory. Admin POSTs run without the typed confirmation, as in CI.
"""

import csv
import io
import zipfile

from django.test import Client, override_settings
from django.urls import reverse
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.tests.admin.support import admin_user, builder_config, builder_data
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question, email_question
from apps.dynamic_forms.tests.helpers import layout, make_page, place_form, question

SLUG = "project-proposal"

V1_ITEMS = [
    layout("sec_intro", "section", "About the project"),
    question("q_title", "short_text", "Project title", required=True),
    {**email_question("q_contact", required=True), "label": "Contact email"},
    question("q_files", "file_upload", "Proposal", config={"allowed_types": ["pdf", "docx"], "max_files": 2}),
]
# Version 2 links the respondent's account: a prefilled name and a chosen account email.
V2_ITEMS = [
    *V1_ITEMS[:1],
    account_question("q_name", "full_name", "Your name", required=True),
    account_question("q_account_email", "email", "Account email", required=True),
    *V1_ITEMS[1:],
]


def admin_url(name: str, *args) -> str:
    return reverse(f"admin:dynamic_forms_{name}", args=list(args))


def read_csv(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))


def read_xlsx(content: bytes) -> list[list]:
    sheet = load_workbook(io.BytesIO(content))["Responses"]
    return [["" if cell is None else cell for cell in row] for row in sheet.iter_rows(values_only=True)]


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class FlowTestCase(FormApiTestCase):
    """``self.admin`` is a logged-in owner Admin (Django client); ``self.guest`` is an anonymous API client."""

    def setUp(self):
        super().setUp()
        self.owner = admin_user("Olivia")
        self.admin = Client()
        self.admin.force_login(self.owner)
        self.guest = APIClient()

    # -- admin ---------------------------------------------------------------------------------------------------
    def create_form_in_admin(self) -> DynamicForm:
        data = {"title": "Project Proposal", "slug": SLUG, "description": "Tell us about your project."}
        response = self.admin.post(
            admin_url("dynamicform_add"), {**data, "access_mode": "public", "allowed_email_domains": ""}
        )
        form = DynamicForm.objects.get(slug=SLUG)
        self.assertRedirects(response, admin_url("dynamicform_change", form.pk), fetch_redirect_response=False)
        return form

    def save_in_builder(self, form, items, **fields) -> DynamicForm:
        """Open the builder page and save it with ``items`` as the questions (and ``fields`` changed)."""
        url = admin_url("dynamicform_change", form.pk)
        page = self.admin.get(url)
        self.assertEqual(page.status_code, 200)
        response = self.admin.post(url, builder_data(page, items, **fields))
        if response.status_code != 302:
            errors = response.context["adminform"].form.errors
            self.fail(f"The builder refused the save: {dict(errors)} {builder_config(response)['errors']}")
        form.refresh_from_db()
        return form

    def publish_in_admin(self, form):
        response = self.admin.post(admin_url("dynamicform_publish", form.pk), {"draft_revision": form.draft_revision})
        self.assertRedirects(response, admin_url("dynamicform_change", form.pk), fetch_redirect_response=False)
        form.refresh_from_db()
        return form.published_version

    # -- CMS -----------------------------------------------------------------------------------------------------
    def place_on_pages(self, form) -> dict:
        """Two published pages: /apply holds the form twice (a repeated block), /partners once."""
        apply_page = make_page(route="/apply", title="Apply now")
        partners = make_page(route="/partners", title="Partners")
        blocks = {
            "apply_first": place_form(form, apply_page, sort_order=0, show_progress=False),
            "apply_repeat": place_form(form, apply_page, sort_order=2, width="wide"),
            "partners": place_form(form, partners, sort_order=0),
        }
        for block in blocks.values():
            block.full_clean()  # the CMS validation path resolves the reference through the block extension
        return blocks

    # -- exports -------------------------------------------------------------------------------------------------
    def archive_of(self, export) -> zipfile.ZipFile:
        response = self.admin.get(admin_url("dynamicformexport_download", export.pk))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Cache-Control"].startswith("private, no-store"), response["Cache-Control"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        return zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content)))
