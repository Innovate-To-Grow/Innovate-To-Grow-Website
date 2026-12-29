"""Compare MCP attachment delivery to the signed-in Helpdesk download."""

from base64 import b64decode

from django.urls import reverse

from apps.helpdesk.models import TicketAttachment
from apps.helpdesk.tests import corpus
from apps.helpdesk.tests.helpers import receive

from ..workflows import PREVIEW, WorkflowTests, args

OPERATION = "helpdesk.attachment"


class HelpdeskAttachmentTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.pdf = b"%PDF-1.7 " + b"fixture content\n" * 2200
        self.archive = b"PK\x03\x04archive fixture"
        self.ticket = receive(
            corpus.message(
                message_id="<mcp-attachments@example.invalid>",
                attachments=[
                    ("fixture.pdf", self.pdf, "application/pdf"),
                    ("fixture.zip", self.archive, "application/zip"),
                    ("blocked.exe", b"MZ\x90\x00", "application/octet-stream"),
                ],
            ),
            graph_id="mcp-attachment-fixture",
        )
        self.client.force_login(self.admin)

    def parameters(self, filename):
        attachment = TicketAttachment.objects.get(message__ticket=self.ticket, filename=filename)
        return {"pk": str(self.ticket.pk), "attachment_id": str(attachment.pk)}

    def browser(self, parameters, *, confirm=False):
        url = reverse(
            "admin:helpdesk_ticket_attachment",
            args=[parameters["pk"], parameters["attachment_id"]],
        )
        return self.client.get(url, {"confirm": "1"} if confirm else {})

    def test_matches_admin_bytes_across_chunks(self):
        parameters = self.parameters("fixture.pdf")
        expected = self.browser(parameters)
        self.assertEqual(expected.status_code, 200)
        first = self.inspect(OPERATION, **parameters)
        self.assertGreater(first["next_offset"], 0)
        last = self.inspect(OPERATION, **parameters, offset=first["next_offset"])
        self.assertIsNone(last["next_offset"])
        self.assertEqual(first["content_type"], expected["Content-Type"])
        self.assertEqual(first["content_disposition"], expected["Content-Disposition"])
        actual = b64decode(first["content_base64"]) + b64decode(last["content_base64"])
        self.assertEqual(actual, expected.content)
        self.assertIn("past the end", self.fails(PREVIEW, args(OPERATION, **parameters, offset=len(self.pdf) + 1)))

    def test_archive_warning_and_blocked_files_match_admin(self):
        parameters = self.parameters("fixture.zip")
        warning = self.inspect(OPERATION, **parameters)
        self.assertIn("archive_warning", warning)
        self.assertNotIn("content_base64", warning)
        actual = self.inspect(OPERATION, **parameters, acknowledge_archive=True)
        self.assertEqual(b64decode(actual["content_base64"]), self.browser(parameters, confirm=True).content)
        self.fails(PREVIEW, args(OPERATION, **self.parameters("blocked.exe")))
        self.fails(PREVIEW, args(OPERATION, pk=str(self.ticket.pk), attachment_id="not-a-uuid"))
