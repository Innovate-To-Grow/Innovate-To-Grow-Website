from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient


class LayoutTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()

    def layout(self):
        response = self.client.get("/layout/")
        self.assertEqual(response.status_code, 200)
        return response.json()
