"""Member uploads on member-only forms: linked to the member, kept across an edit, the file metadata the own-response
GET returns, and the form-wide total."""

from rest_framework.test import APIClient

from apps.dynamic_forms.access import grant_all
from apps.dynamic_forms.constants import UploadStatus
from apps.dynamic_forms.models import DynamicFormResponse, DynamicFormUpload
from apps.dynamic_forms.services.uploads import can_download
from apps.dynamic_forms.tests.api.support import FormApiTestCase, pdf_bytes, upload_file
from apps.dynamic_forms.tests.helpers import make_admin, make_member, question

EDITING = {"allow_response_editing": True, "edit_window_hours": 24}
ITEMS = [
    question("q_file", "file_upload", "Proposal", config={"max_files": 2}),
    question("q_other", "file_upload", "Other"),
]


class MemberFileTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS, access_mode="login_required", settings=EDITING)
        self.member = make_member(email="kim@example.com")
        self.client.force_authenticate(self.member)

    def test_files_are_linked_to_the_member_and_kept_when_editing(self):
        first = self.upload(self.form, self.version).data["id"]
        upload = DynamicFormUpload.objects.get(pk=first)
        self.assertEqual((upload.member, upload.guest_ref), (self.member, ""))
        created = self.submit(self.form, self.version, {"q_file": [first]})
        self.assertEqual(created.status_code, 201, created.data)
        second = self.upload(self.form, self.version).data["id"]
        url = self.url(self.form, f"responses/{created.data['id']}/")
        self.assertEqual(self.client.get(url).data["answers"], {"q_file": [first]})

        edited = self.client.put(
            url, {"version_id": str(self.version.pk), "answers": {"q_file": [first, second]}}, format="json"
        )

        self.assertEqual(edited.status_code, 200, edited.data)
        response = DynamicFormResponse.objects.get(pk=created.data["id"])
        self.assertEqual(response.answers["items"][0]["value"], [first, second])
        statuses = set(DynamicFormUpload.objects.filter(response=response).values_list("status", flat=True))
        self.assertEqual(statuses, {UploadStatus.ATTACHED})

    def test_the_own_response_lists_the_current_files_and_a_replaced_file_is_not_served(self):
        old = self.upload(self.form, self.version, file=upload_file("Budget v1.pdf")).data["id"]
        created = self.submit(self.form, self.version, {"q_file": [old]})
        url = self.url(self.form, f"responses/{created.data['id']}/")
        size = len(pdf_bytes())
        meta = {"upload_id": old, "name": "Budget v1.pdf", "size": size, "content_type": "application/pdf"}
        self.assertEqual(self.client.get(url).data["files"], {"q_file": [meta]})
        new = self.upload(self.form, self.version, file=upload_file("Budget v2.pdf")).data["id"]

        edited = self.client.put(url, {"version_id": str(self.version.pk), "answers": {"q_file": [new]}}, format="json")

        self.assertEqual(edited.status_code, 200, edited.data)
        files = self.client.get(url).data["files"]
        self.assertEqual([(file["upload_id"], file["name"]) for file in files["q_file"]], [(new, "Budget v2.pdf")])
        self.assertEqual(set(files["q_file"][0]), {"upload_id", "name", "size", "content_type"})
        replaced = DynamicFormUpload.objects.get(pk=old)
        self.assertEqual((replaced.status, str(replaced.response_id)), (UploadStatus.ATTACHED, created.data["id"]))
        admin = make_admin(email="owner@example.com")
        grant_all(self.form, admin)
        self.assertFalse(can_download(replaced, user=admin))
        self.assertTrue(can_download(DynamicFormUpload.objects.get(pk=new), user=admin))

    def test_another_members_attached_file_is_not_usable_in_an_edit(self):
        other = APIClient()
        other.force_authenticate(make_member(email="lee@example.com"))
        foreign = self.upload(self.form, self.version, client=other).data["id"]
        self.submit(self.form, self.version, {"q_file": [foreign]}, client=other)
        created = self.submit(self.form, self.version, {"q_file": []})
        url = self.url(self.form, f"responses/{created.data['id']}/")
        refused = self.client.put(
            url, {"version_id": str(self.version.pk), "answers": {"q_file": [foreign]}}, format="json"
        )
        self.assertEqual((refused.status_code, refused.data["code"]), (400, "invalid_answers"))

    def test_the_files_of_one_submission_must_fit_the_form_total(self):
        form, version = self.publish(ITEMS, access_mode="login_required", settings={"max_total_upload_mb": 1})
        first = self.upload(form, version, "q_file").data["id"]
        second = self.upload(form, version, "q_other").data["id"]
        DynamicFormUpload.objects.update(size=600 * 1024)
        response = self.submit(form, version, {"q_file": [first], "q_other": [second]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(response.data["field_errors"]), ["q_file"])
        self.assertIn("1 MB", response.data["field_errors"]["q_file"][0])
