"""The phone-code views answer 400, not 500, for a JSON number where text belongs or a body that is not an object."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.event.tests.helpers import load_urlconf, make_event, make_member

SEND = "/event/send-phone-code/"
VERIFY = "/event/verify-phone-code/"


class PhoneCodeBodyTypesTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        load_urlconf()

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(make_member())
        self.event = make_event(registration_open=True, collect_phone=True, verify_phone=True, slug="demo-day")

    def post(self, url, body):
        return self.client.post(url, body, format="json")

    def test_numeric_phone_on_send_is_a_bad_request(self):
        response = self.post(SEND, {"phone": 2095550100, "event_slug": "demo-day"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Phone number is required.")

    def test_numeric_code_on_verify_is_a_bad_request(self):
        response = self.post(VERIFY, {"phone": "2095550100", "code": 123456, "event_slug": "demo-day"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Phone and code are required.")

    def test_numeric_phone_on_verify_is_a_bad_request(self):
        response = self.post(VERIFY, {"phone": 2095550100, "code": "123456", "event_slug": "demo-day"})

        self.assertEqual(response.status_code, 400)

    def test_array_bodies_are_bad_requests(self):
        for url in (SEND, VERIFY):
            with self.subTest(url=url):
                response = self.post(url, ["2095550100", "123456"])

                self.assertEqual(response.status_code, 400)
