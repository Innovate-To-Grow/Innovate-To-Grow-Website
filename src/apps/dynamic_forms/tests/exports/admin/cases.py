"""The admin export tests' base: the owner is logged in, typed confirmation is off, URLs by name."""

from django.contrib.messages import get_messages
from django.test import override_settings
from django.urls import reverse

from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import question

PDF = b"%PDF-1.4 file"


def export_url(name, export=None):
    args = [export.pk] if export is not None else []
    return reverse(f"admin:dynamic_forms_dynamicformexport_{name}", args=args)


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False, BACKGROUND_JOBS_ENABLED=False)
class ExportAdminCase(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.version = publish_items(
            self.form,
            [
                question("q_title", "short_text", "Project title"),
                question("q_file", "file_upload", "Proposal", config={"allowed_types": ["pdf"], "max_files": 2}),
            ],
        )
        self.first = respond(self.form, self.version, {"q_title": "One"}, files={"q_file": [("Plan.pdf", PDF, {})]})
        self.second = respond(self.form, self.version, {"q_title": "Two"})
        self.client.force_login(self.owner)

    def messages_of(self, response) -> list[str]:
        return [str(message) for message in get_messages(response.wsgi_request)]
