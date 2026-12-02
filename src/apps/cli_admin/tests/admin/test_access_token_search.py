"""Searching the CLI Access Tokens admin (the kill switch) by member or IP (s17-07)."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.cli_admin.models import CliAccessToken
from apps.cli_admin.tests.helpers import make_member, make_superuser

CHANGELIST = reverse("admin:cli_admin_cliaccesstoken_changelist")


class AccessTokenSearchTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(make_superuser(email="admin@example.com"))
        self.member = make_member(email="robin.token@example.org", first_name="Robin", last_name="Tokenholder")
        self.other = make_member(email="sam.other@example.org", first_name="Sam", last_name="Other")
        for number, member in enumerate((self.member, self.other)):
            raw = CliAccessToken.generate_raw_token()
            CliAccessToken.objects.create(
                token_hash=CliAccessToken.hash_token(raw), member=member, created_ip=f"192.0.2.{number + 10}"
            )

    def found(self, query):
        response = self.client.get(CHANGELIST, {"q": query})
        self.assertEqual(response.status_code, 200)
        return list(response.context["cl"].result_list)

    def test_search_by_name_email_or_ip(self):
        for query in ("Tokenholder", "robin.token@example.org", "192.0.2.10"):
            with self.subTest(query=query):
                self.assertEqual([token.member for token in self.found(query)], [self.member])

    def test_search_without_a_match_is_empty(self):
        self.assertEqual(self.found("nobody-matches-this"), [])
