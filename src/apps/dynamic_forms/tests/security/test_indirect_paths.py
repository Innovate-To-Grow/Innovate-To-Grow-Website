"""The retired admin API must not expose form records or step-up grants."""

from django.apps import apps
from django.test import SimpleTestCase
from django.urls import Resolver404, resolve


class IndirectPathTests(SimpleTestCase):
    def test_the_retired_record_routes_do_not_resolve_for_protected_models(self):
        protected = [*apps.get_app_config("dynamic_forms").get_models(), apps.get_model("authn.AccountStepUpGrant")]
        for model in protected:
            path = f"/admin-api/records/{model._meta.app_label}/{model._meta.model_name}/"
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)
