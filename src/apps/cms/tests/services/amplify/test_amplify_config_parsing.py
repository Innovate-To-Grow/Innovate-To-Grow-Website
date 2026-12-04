"""Amplify configuration snapshots: revision ordering, boolean coercion and rejection of unsafe proxy URLs."""

from django.test import SimpleTestCase, override_settings

from apps.cms.services.amplify.config import (
    AmplifyRedirectConfigurationError,
    _configuration_revision_key,
    _configured_amplify_configuration,
    _configured_proxy_admin_paths,
    _resolved_amplify_configuration,
)

VALID = {
    "app_id": "app1",
    "region": "us-west-2",
    "backend_proxy_url": "https://api.example.com/",
    "config_revision": "1",
}


class RevisionKeyTests(SimpleTestCase):
    def test_numeric_dotted_revisions_compare_numerically(self):
        self.assertEqual(_configuration_revision_key({"config_revision": "123.2"}), (123, 2))
        self.assertGreater(
            _configuration_revision_key({"config_revision": "10.1"}),
            _configuration_revision_key({"config_revision": "9.9"}),
        )

    def test_missing_or_malformed_revisions_are_generation_zero(self):
        for configuration in (
            None,
            [],
            {},
            {"config_revision": "abc"},
            {"config_revision": "1..2"},
            {"config_revision": "-1"},
        ):
            with self.subTest(configuration=configuration):
                self.assertEqual(_configuration_revision_key(configuration), (0,))


class ProxyAdminPathsSettingTests(SimpleTestCase):
    def test_string_and_bool_settings(self):
        for value, expected in (
            (True, True),
            (False, False),
            ("Yes", True),
            (" on ", True),
            ("0", False),
            (None, False),
        ):
            with self.subTest(value=value), override_settings(AMPLIFY_PROXY_ADMIN_PATHS=value):
                self.assertIs(_configured_proxy_admin_paths(), expected)

    @override_settings(AMPLIFY_CONFIG_REVISION="  ", AMPLIFY_BACKEND_PROXY_URL=" https://api.example.com/ ")
    def test_snapshot_normalizes_blank_revision_and_trailing_slash(self):
        snapshot = _configured_amplify_configuration()
        self.assertEqual(snapshot["config_revision"], "0")
        self.assertEqual(snapshot["backend_proxy_url"], "https://api.example.com")


class ResolvedConfigurationTests(SimpleTestCase):
    def test_non_dict_and_missing_app_id_are_rejected(self):
        with self.assertRaisesMessage(AmplifyRedirectConfigurationError, "configuration is invalid"):
            _resolved_amplify_configuration(["not", "a", "dict"])
        with self.assertRaisesMessage(AmplifyRedirectConfigurationError, "AMPLIFY_APP_ID is not configured."):
            _resolved_amplify_configuration({**VALID, "app_id": "  "})

    def test_unsafe_backend_proxy_urls_are_rejected(self):
        for url in (
            "",
            "javascript:alert(1)",
            "ftp://api.example.com",
            "https://",
            "https://api.example.com/?x=1",
            "https://api.example.com/#f",
            "//api.example.com",
        ):
            with (
                self.subTest(url=url),
                self.assertRaisesMessage(AmplifyRedirectConfigurationError, "AMPLIFY_BACKEND_PROXY_URL"),
            ):
                _resolved_amplify_configuration({**VALID, "backend_proxy_url": url})

    def test_defaults_and_string_flags_are_normalized(self):
        resolved = _resolved_amplify_configuration({**VALID, "region": " ", "proxy_admin_paths": "TRUE"})
        self.assertEqual(resolved["region"], "us-west-2")
        self.assertIs(resolved["proxy_admin_paths"], True)
        self.assertIs(
            _resolved_amplify_configuration({**VALID, "proxy_admin_paths": "nope"})["proxy_admin_paths"], False
        )
