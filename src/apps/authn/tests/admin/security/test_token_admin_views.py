"""The token pages still do everything a read-only page should: list, search, sort and open a row."""

from django.contrib import admin
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .token_admin_case import MODELS, TokenAdminCase


def _listed(response):
    return [row.pk for row in response.context["cl"].result_list]


class TokenAdminListTests(TokenAdminCase):
    def test_each_list_shows_its_rows(self):
        outstanding = self.client.get(self.url("outstandingtoken", "changelist"))
        blacklisted = self.client.get(self.url("blacklistedtoken", "changelist"))

        self.assertEqual(outstanding.status_code, 200)
        self.assertCountEqual(_listed(outstanding), [self.live_row.pk, self.revoked_row.pk])
        self.assertContains(outstanding, self.live["jti"])
        self.assertEqual(blacklisted.status_code, 200)
        self.assertEqual(_listed(blacklisted), [self.blacklist_row.pk])
        self.assertContains(blacklisted, self.revoked["jti"])
        self.assertNotContains(blacklisted, self.live["jti"])

    def test_outstanding_tokens_are_searched_by_jti_and_by_member(self):
        url = self.url("outstandingtoken", "changelist")

        self.assertEqual(_listed(self.client.get(url, {"q": self.live["jti"]})), [self.live_row.pk])
        self.assertCountEqual(
            _listed(self.client.get(url, {"q": str(self.member.pk)})), [self.live_row.pk, self.revoked_row.pk]
        )
        self.assertEqual(_listed(self.client.get(url, {"q": "no-such-token"})), [])

    def test_blacklisted_tokens_are_searched_by_jti_and_by_member(self):
        url = self.url("blacklistedtoken", "changelist")

        self.assertEqual(_listed(self.client.get(url, {"q": self.revoked["jti"]})), [self.blacklist_row.pk])
        self.assertEqual(_listed(self.client.get(url, {"q": str(self.member.pk)})), [self.blacklist_row.pk])
        self.assertEqual(_listed(self.client.get(url, {"q": self.live["jti"]})), [])  # live, so not on this list

    def test_every_column_sorts_both_ways(self):
        for model in MODELS:
            columns = len(admin.site._registry[type(self.rows[model])].list_display)
            for position in range(1, columns + 1):
                for order in (f"{position}", f"-{position}"):
                    with self.subTest(model=model, order=order):
                        response = self.client.get(self.url(model, "changelist"), {"o": order})

                        self.assertEqual(response.status_code, 200)

    def test_a_list_does_not_query_once_per_row(self):
        # ``select_related`` on the member (for a blacklisted token also on its token) keeps the count flat.
        def queries(model):
            with CaptureQueriesContext(connection) as captured:
                self.client.get(self.url(model, "changelist"))
            return len(captured)

        for model in MODELS:
            queries(model)  # a first request also fills caches (content types, the session), which later ones skip
        before = {model: queries(model) for model in MODELS}
        for number in range(5):
            token = OutstandingToken.objects.create(
                user=self.member, jti=f"extra-{number}", token="x", expires_at=self.live_row.expires_at
            )
            BlacklistedToken.objects.create(token=token)

        for model in MODELS:
            with self.subTest(model=model):
                self.assertEqual(queries(model), before[model])


class TokenAdminRowTests(TokenAdminCase):
    def test_a_row_opens_and_shows_its_token(self):
        for model, jti in (("outstandingtoken", self.live["jti"]), ("blacklistedtoken", self.revoked["jti"])):
            with self.subTest(model=model):
                response = self.client.get(self.url(model, "change", self.rows[model].pk))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, jti)

    def test_a_row_opens_for_viewing_only(self):
        for model in MODELS:
            with self.subTest(model=model):
                context = self.client.get(self.url(model, "change", self.rows[model].pk)).context

                self.assertTrue(context["has_view_permission"])
                self.assertFalse(context["has_add_permission"])
                self.assertFalse(context["has_change_permission"])
                self.assertFalse(context["has_delete_permission"])
                fields = [field for fieldset in context["adminform"] for line in fieldset for field in line]
                self.assertTrue(fields)
                self.assertTrue(all(field.is_readonly for field in fields))


class TokenAdminAccessTests(TokenAdminCase):
    def assert_sent_to_sign_in(self):
        pages = [self.url(model, "changelist") for model in MODELS]
        pages += [self.url(model, "change", self.rows[model].pk) for model in MODELS]
        for page in pages:
            with self.subTest(page=page):
                response = self.client.get(page)

                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login/", response["Location"])

    def test_signed_out_visitors_are_sent_to_sign_in(self):
        self.client.logout()

        self.assert_sent_to_sign_in()

    def test_regular_members_are_sent_to_sign_in(self):
        self.client.force_login(self.member)

        self.assert_sent_to_sign_in()
