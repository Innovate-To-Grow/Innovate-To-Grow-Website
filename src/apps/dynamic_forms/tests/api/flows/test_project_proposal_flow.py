"""End to end through real code (no browser), acceptance scenario 1 plus the export path of the brief.

An admin creates the Project Proposal form in the admin, builds and publishes it and places it on two CMS pages (one
page holds it twice). A guest answers from the repeated block with a verified email address and a file. The admin then
links the form to accounts and publishes version 2, and a member answers from the other page with the prefilled name,
a chosen account email and a file. The admin sees one combined list with each source and exports a complete ZIP whose
spreadsheets point at the archived files.
"""

from django.test import override_settings
from rest_framework.test import APIClient

from apps.authn.models import ContactEmail
from apps.dynamic_forms.constants import ExportFormat, ExportStatus
from apps.dynamic_forms.models import DynamicFormExport, DynamicFormResponse
from apps.dynamic_forms.tests.api.support.files import docx_bytes, pdf_bytes, upload_file
from apps.dynamic_forms.tests.helpers import make_member

from .support import SLUG, V1_ITEMS, V2_ITEMS, FlowTestCase, admin_url, read_csv, read_xlsx

PROPOSAL = pdf_bytes(300)
BUDGET = docx_bytes()
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
GUEST_FILE = "Attachments/0001_Guest/Budget.docx"
MEMBER_FILE = "Attachments/0002_Alex_Example/Proposal.pdf"


def account_emails(member) -> list[tuple]:
    rows = ContactEmail.objects.filter(member=member).values_list(
        "email_address", "email_type", "verified", "subscribe"
    )
    return sorted(rows)


@override_settings(BACKGROUND_JOBS_ENABLED=False, DYNAMIC_FORMS_EXPORTS_RUN_SYNC=True)
class ProjectProposalFlowTests(FlowTestCase):
    def test_create_publish_place_submit_review_and_export(self):
        form = self.create_form_in_admin()
        form = self.save_in_builder(form, V1_ITEMS, confirmation_type="message", confirmation_message="Thank you!")
        first_version = self.publish_in_admin(form)
        blocks = self.place_on_pages(form)
        guest_response = self.guest_submits(form, first_version)

        form = self.save_in_builder(form, V2_ITEMS, access_mode="login_required")
        second_version = self.publish_in_admin(form)
        self.assertEqual((first_version.number, second_version.number), (1, 2))
        member, member_response = self.member_submits(form, second_version)

        self.assert_sources(blocks, guest_response, member_response, member)
        self.admin_reviews(form, guest_response, member_response)
        self.admin_exports(form)

    # -- respondents ---------------------------------------------------------------------------------------------
    def guest_submits(self, form, version) -> DynamicFormResponse:
        definition = self.guest.get(f"/dynamic-forms/{SLUG}/")
        self.assertEqual((definition.data["status"], definition.data["version"]["number"]), ("open", 1))
        contact = self.verified_answer(form, version, "q_contact", "guest@example.org", client=self.guest)
        budget = upload_file("Budget.docx", BUDGET, DOCX)
        upload = self.upload(form, version, "q_files", budget, client=self.guest)
        self.assertEqual(upload.status_code, 201, upload.data)
        answers = {"q_title": "Solar bikes", "q_contact": contact, "q_files": [upload.data["id"]]}
        source = {"kind": "page", "route": "/apply", "sort_order": 2}
        result = self.submit(form, version, answers, client=self.guest, source=source)
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["confirmation"]["message"], "Thank you!")
        return DynamicFormResponse.objects.get(pk=result.data["id"])

    def member_submits(self, form, version):
        member = make_member(email="alex@ucmerced.edu", first_name="Alex", last_name="Example")
        lab = ContactEmail.objects.create(
            member=member, email_address="alex@lab.example.org", email_type="other", verified=True
        )
        before = account_emails(member)
        client = APIClient()
        client.force_authenticate(member)
        context = client.get(f"/dynamic-forms/{SLUG}/me/")
        self.assertEqual(context.status_code, 200, context.data)
        self.assertEqual(
            (context.data["profile"]["first_name"], context.data["profile"]["last_name"]), ("Alex", "Example")
        )
        self.assertEqual(
            {row["address"] for row in context.data["emails"]}, {"alex@ucmerced.edu", "alex@lab.example.org"}
        )
        upload = self.upload(form, version, "q_files", upload_file("Proposal.pdf", PROPOSAL), client=client)
        self.assertEqual(upload.status_code, 201, upload.data)
        answers = {
            "q_name": {"expected": {"first": "Alex", "middle": "", "last": "Example"}},
            "q_account_email": {"contact_id": str(lab.pk)},
            "q_title": "Campus compost",
            "q_contact": "alex@ucmerced.edu",  # verified on the account: no code needed
            "q_files": [upload.data["id"]],
        }
        source = {"kind": "page", "route": "/partners", "sort_order": 0}
        result = self.submit(form, version, answers, client=client, source=source)
        self.assertEqual(result.status_code, 201, result.data)
        stored = DynamicFormResponse.objects.get(pk=result.data["id"])
        entries = {entry["id"]: entry for entry in stored.answers["items"]}
        self.assertEqual(entries["q_account_email"]["value"], "alex@lab.example.org")
        self.assertEqual(entries["q_contact"]["verification"], "account_contact")
        self.assertEqual(account_emails(member), before)  # choosing a contact and submitting never write the account
        return member, stored

    # -- admin -----------------------------------------------------------------------------------------------------
    def assert_sources(self, blocks, guest_response, member_response, member):
        self.assertEqual((guest_response.number, guest_response.version.number), (1, 1))
        self.assertEqual((member_response.number, member_response.version.number), (2, 2))
        self.assertEqual(
            (guest_response.source_block_id, guest_response.source_sort_order, guest_response.source_title),
            (blocks["apply_repeat"].pk, 2, "Apply now"),
        )
        self.assertEqual(
            (member_response.source_block_id, member_response.source_route), (blocks["partners"].pk, "/partners")
        )
        self.assertEqual((guest_response.member_id, guest_response.respondent_label), (None, "Guest"))
        self.assertEqual((member_response.member_id, member_response.respondent_label), (member.pk, "Alex Example"))

    def admin_reviews(self, form, guest_response, member_response):
        page = self.admin.get(admin_url("dynamicformresponse_changelist"), {"form__id__exact": str(form.pk)})
        self.assertEqual(page.status_code, 200)
        self.assertEqual({row.pk for row in page.context["cl"].result_list}, {guest_response.pk, member_response.pk})
        self.assertContains(page, "Apply now (/apply)")
        self.assertContains(page, "Partners (/partners)")
        detail = self.admin.get(admin_url("dynamicformresponse_change", member_response.pk))
        self.assertContains(detail, "Proposal.pdf")
        self.assertContains(detail, "alex@lab.example.org")

    def admin_exports(self, form):
        data = {"form": str(form.pk), "format": ExportFormat.COMPLETE_ZIP, "scope": "all"}
        with self.captureOnCommitCallbacks(execute=True):
            response = self.admin.post(admin_url("dynamicformexport_request"), data)
        export = DynamicFormExport.objects.get(form=form)
        self.assertRedirects(response, admin_url("dynamicformexport_change", export.pk), fetch_redirect_response=False)
        export.refresh_from_db()
        self.assertEqual((export.status, export.total, export.omissions), (ExportStatus.COMPLETED, 2, []))
        self.assertRegex(export.filename, r"^Project-Proposal-\d{4}-\d{2}-\d{2}\.zip$")

        archive = self.archive_of(export)
        self.assertEqual(set(archive.namelist()), {"Responses.xlsx", "Responses.csv", GUEST_FILE, MEMBER_FILE})
        self.assertEqual((archive.read(GUEST_FILE), archive.read(MEMBER_FILE)), (BUDGET, PROPOSAL))
        rows = read_csv(archive.read("Responses.csv"))
        self.assertEqual([[str(cell) for cell in row] for row in read_xlsx(archive.read("Responses.xlsx"))], rows)
        records = [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]
        self.assert_records(records, set(archive.namelist()))

    def assert_records(self, records, names):
        guest, member = sorted(records, key=lambda record: int(record["Number"]))
        self.assertEqual((guest["Source route"], guest["Source page title"]), ("/apply", "Apply now"))
        self.assertEqual((member["Source route"], member["Source page title"]), ("/partners", "Partners"))
        self.assertEqual((guest["Respondent"], member["Respondent"]), ("Guest", "Alex Example"))
        self.assertEqual((guest["Proposal"], member["Proposal"]), (GUEST_FILE, MEMBER_FILE))
        self.assertEqual((guest["Contact email"], guest["Contact email — verified"]), ("guest@example.org", "Yes"))
        self.assertEqual((guest["Form version"], member["Form version"]), ("1", "2"))
        self.assertEqual((member["Your name — First"], member["Your name — Last"]), ("Alex", "Example"))
        self.assertEqual((guest["Your name — First"], guest["Account email"]), ("", ""))  # not asked in version 1
        self.assertEqual((member["Account email"], member["Account email — verified"]), ("alex@lab.example.org", "Yes"))
        cited = {path for record in records for cell in record.values() for path in cell.splitlines()}
        self.assertLessEqual({path for path in cited if path.startswith("Attachments/")}, names)
