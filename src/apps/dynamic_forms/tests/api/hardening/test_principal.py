"""A guest principal can never be made equal to a signed-in member's (DESIGN 5.6/11): the browser chooses its own
session cookie, so the member-derived reference used on public forms must not be reachable from any cookie value."""

from django.conf import settings
from rest_framework.test import APIClient

from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import make_member, question


class PrincipalSeparationTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish([question("q_file", "file_upload", "File")])  # a PUBLIC form
        self.member = make_member(email="owner@example.com")
        self.owner = APIClient()
        self.owner.force_authenticate(self.member)
        self.forger = APIClient()
        self.forger.cookies[settings.SESSION_COOKIE_NAME] = f"dynamic-form-member:{self.member.pk}"

    def test_a_forged_session_cookie_cannot_use_or_remove_a_members_upload(self):
        upload_id = self.upload(self.form, self.version, client=self.owner).data["id"]
        removed = self.forger.delete(self.url(self.form, f"uploads/{upload_id}/"))
        self.assertEqual(removed.status_code, 404)
        attached = self.submit(self.form, self.version, {"q_file": [upload_id]}, client=self.forger)
        self.assertEqual((attached.status_code, attached.data["code"]), (400, "invalid_answers"))
        self.assertEqual(DynamicFormUpload.objects.get(pk=upload_id).status, "temporary")

    def test_a_forged_session_cookie_cannot_replay_a_members_submission(self):
        first = self.submit(self.form, self.version, {}, client=self.owner, key="5b0d5f9e-9d4f-4cbe-8f8e-0000000000aa")
        self.assertEqual(first.status_code, 201, first.data)
        replay = self.submit(
            self.form, self.version, {}, client=self.forger, key="5b0d5f9e-9d4f-4cbe-8f8e-0000000000aa"
        )
        self.assertEqual((replay.status_code, replay.data["code"]), (409, "submission_conflict"))
        self.assertNotIn("id", replay.data)

    def test_the_members_own_requests_still_share_one_principal(self):
        upload_id = self.upload(self.form, self.version, client=self.owner).data["id"]
        response = self.submit(self.form, self.version, {"q_file": [upload_id]}, client=self.owner)
        self.assertEqual(response.status_code, 201, response.data)
