"""The public assistant's history, context and input-token caps can be edited in the admin.

The three caps existed on the config model (with defaults) but were in no fieldset, so operators could not adjust
them; a conversation over the input cap could only be fixed in the database.
"""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.event.tests.helpers import make_superuser
from apps.system_intelligence.models import SystemIntelligenceConfig

CAPS = (
    "public_assistant_max_history_chars",
    "public_assistant_max_context_chars",
    "public_assistant_max_estimated_input_tokens",
)


class PublicLimitFieldsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(make_superuser())
        self.config = SystemIntelligenceConfig.objects.create(name="Assistant", is_active=True)

    def test_the_caps_render_as_editable_inputs(self):
        url = reverse("admin:system_intelligence_systemintelligenceconfig_change", args=[self.config.pk])
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        for field in CAPS:
            with self.subTest(field):
                self.assertContains(response, f'name="{field}"')
