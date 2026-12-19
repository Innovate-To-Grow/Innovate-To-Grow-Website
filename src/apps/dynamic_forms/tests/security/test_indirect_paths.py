"""Indirect paths to form data stay closed: the CLI catalogue never exposes dynamic forms."""

from django.apps import apps
from django.test import TestCase

from apps.cli_admin.views.models import _is_cli_denied


class IndirectPathTests(TestCase):
    def test_the_cli_catalogue_hides_every_form_model(self):
        for model in apps.get_app_config("dynamic_forms").get_models():
            for write in (False, True):
                with self.subTest(model=model._meta.label, write=write):
                    self.assertTrue(_is_cli_denied(model, write=write))
