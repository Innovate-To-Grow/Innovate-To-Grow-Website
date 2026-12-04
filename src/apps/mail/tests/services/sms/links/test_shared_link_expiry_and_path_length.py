"""A shared link is valid from the text that carries it, and an over-long redirect path never reaches a column."""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.mail.models import SmsLinkToken
from apps.mail.redirects import is_safe_internal_redirect_path, is_strict_internal_path
from apps.mail.services.sms import links
from apps.mail.services.sms.links.issuing import SIGN_IN_PATH
from apps.mail.services.tokens.login_links import create_login_link
from apps.mail.tests.services.sms.links.test_issue_and_open import _IssueAndOpenCase, token_of

LONG_PATH = "/event-registration?event=" + "a" * 200


@override_settings(FRONTEND_URL="https://i2g.example.edu")
class SharedLinkExpiryTests(_IssueAndOpenCase):
    def _shared(self, validity_days=3):
        return links.shared_link(
            campaign=self.campaign, purpose=links.Purpose.EVENT, redirect_path="/x", validity_days=validity_days
        )

    def test_a_later_text_revives_an_expired_shared_link(self):
        url = self._shared()
        SmsLinkToken.objects.update(expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self._shared(), url)
        self.assertEqual(links.open_link(token_of(url)).kind, "redirect")

    def test_a_revoked_shared_link_stays_revoked(self):
        url = self._shared()
        links.revoke_links(SmsLinkToken.objects.all())
        self._shared()
        self.assertEqual(links.open_link(token_of(url)).code, "expired")

    def test_a_long_redirect_path_falls_back_to_the_sign_in_page(self):
        links.shared_link(campaign=self.campaign, purpose=links.Purpose.EVENT, redirect_path=LONG_PATH, validity_days=3)
        self.assertEqual(SmsLinkToken.objects.get().redirect_path, SIGN_IN_PATH)


class RedirectPathLengthTests(TestCase):
    def test_paths_over_200_characters_are_not_safe(self):
        self.assertFalse(is_safe_internal_redirect_path(LONG_PATH))
        self.assertFalse(is_strict_internal_path(LONG_PATH))
        self.assertTrue(is_safe_internal_redirect_path("/" + "a" * 199))

    def test_login_link_stores_no_over_long_path(self):
        member = self.make_member()
        _url, token = create_login_link(member_id=member.pk, validity_days=3, redirect_path=LONG_PATH)
        self.assertEqual(token.redirect_path, "")

    def make_member(self):
        from apps.event.tests.helpers import make_member

        return make_member(email="long@example.com")
