"""A fresh install of the retired CLI admin app: no models, no ``/admin-api/`` routes, only the archive table."""

from datetime import timedelta

from django.apps import apps as django_apps
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.urls import Resolver404, resolve
from django.utils import timezone

from apps.cli_admin.models.access_token import default_access_token_expiry
from apps.cli_admin.models.authorization_code import default_auth_code_expiry

RETIRED_PATHS = ("/admin-api/whoami/", "/admin-api/oauth/token/", "/admin-api/records/projects/semester/")


class FreshInstallSchemaTests(TestCase):
    def test_only_the_audit_archive_table_remains(self):
        tables = set(connection.introspection.table_names())

        self.assertIn("cli_admin_cliauditlog", tables)
        self.assertNotIn("cli_admin_cliaccesstoken", tables)
        self.assertNotIn("cli_admin_cliauthorizationcode", tables)

    def test_the_archive_actor_column_has_no_foreign_key(self):
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, "cli_admin_cliauditlog")

        self.assertEqual([name for name, info in constraints.items() if info["foreign_key"]], [])

    def test_the_app_defines_no_models(self):
        self.assertEqual(list(django_apps.get_app_config("cli_admin").get_models()), [])
        self.assertEqual([m for m in django_apps.get_models() if m._meta.app_label == "cli_admin"], [])


class RetiredRoutesTests(TestCase):
    def test_admin_api_paths_do_not_resolve(self):
        for path in RETIRED_PATHS:
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)

    def test_admin_api_paths_answer_404(self):
        for path in RETIRED_PATHS:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)


class MigrationDefaultsTests(SimpleTestCase):
    """``0001_initial`` imports these callables by dotted path; they keep their original lifetimes."""

    def assert_expiry(self, func, ttl):
        before = timezone.now()
        value = func()
        self.assertLessEqual(before + ttl, value)
        self.assertLessEqual(value, timezone.now() + ttl)

    def test_access_token_expiry_is_eight_hours_out(self):
        self.assert_expiry(default_access_token_expiry, timedelta(hours=8))

    def test_auth_code_expiry_is_sixty_seconds_out(self):
        self.assert_expiry(default_auth_code_expiry, timedelta(seconds=60))
