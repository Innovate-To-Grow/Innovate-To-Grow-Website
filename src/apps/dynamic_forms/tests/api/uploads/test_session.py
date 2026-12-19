"""Parallel requests from a first-time visitor use the same guest session."""

from django.conf import settings
from rest_framework.test import APIClient

from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import question


class GuestSessionTests(FormApiTestCase):
    def test_session_establishes_a_shared_cookie_before_both_uploads(self):
        form, version = self.publish([question("q_file", "file_upload", "Docs", config={"max_files": 2})])
        self.client.get(self.url(form))
        cookie = settings.SESSION_COOKIE_NAME
        self.assertNotIn(cookie, self.client.cookies)
        url = self.url(form, "session/")
        response = self.client.post(url)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        session = self.client.cookies[cookie].value
        second = APIClient()
        second.cookies[cookie] = session
        first_upload = self.upload(form, version)
        second_upload = self.upload(form, version, client=second)
        self.assertEqual((first_upload.status_code, second_upload.status_code), (201, 201))
        self.assertEqual(self.client.post(url).status_code, 204)
        self.assertEqual(self.client.cookies[cookie].value, session)
        answers = {"q_file": [first_upload.data["id"], second_upload.data["id"]]}
        self.assertEqual(self.submit(form, version, answers, client=second).status_code, 201)

    def test_session_respects_form_access(self):
        form, _ = self.publish([question()], access_mode="login_required")
        self.assertEqual(self.client.post(self.url(form, "session/")).status_code, 403)
