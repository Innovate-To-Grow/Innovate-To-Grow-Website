"""A check-in scan whose JSON body is not an object is a bad request, not a server error."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.event.models import CheckIn
from apps.event.tests.helpers import make_event, make_superuser


class ScanBodyTypesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(make_superuser(email="checkin-admin@example.com"))
        self.check_in = CheckIn.objects.create(event=make_event(name="Check-in Event"), name="Main Entrance")

    def test_array_body_is_a_bad_request(self):
        response = self.client.post(f"/event/check-in/{self.check_in.pk}/scan/", ["I2G-ABC"], format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Barcode or ticket code is required.")
