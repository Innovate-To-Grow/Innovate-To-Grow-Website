"""Nobody adds, changes or deletes a token row through the admin: not even an Admin, and not by any route.

Deleting a Blacklisted Tokens row makes that refresh token usable again until it expires, so every route that could
write is tried, with the typed confirmation on as in production (see ``TokenAdminCase``).
"""

from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

from apps.core.admin.confirmation.pending import SESSION_KEY_PREFIX

from .token_admin_case import MODELS, TokenAdminCase

PENDING_KEY = f"{SESSION_KEY_PREFIX}_token_blacklist_blacklistedtoken"


class TokenAdminWritesRefusedTests(TokenAdminCase):
    def _submission(self, model):
        """A form post that would write, if the page took it."""
        if model == "outstandingtoken":
            return {"jti": "forged", "token": "forged", "expires_at_0": "2030-01-01", "expires_at_1": "00:00:00"}
        return {"token": self.live_row.pk}

    def test_nothing_can_be_added(self):
        before = self.counts()

        for model in MODELS:
            with self.subTest(model=model):
                url = self.url(model, "add")

                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {**self._submission(model), "_save": "Save"}).status_code, 403)

        self.assertEqual(self.counts(), before)

    def test_nothing_can_be_changed(self):
        for model in MODELS:
            with self.subTest(model=model):
                url = self.url(model, "change", self.rows[model].pk)

                response = self.client.post(url, {**self._submission(model), "_save": "Save"})

                self.assertEqual(response.status_code, 403)
        self.live_row.refresh_from_db()
        self.blacklist_row.refresh_from_db()
        self.assertEqual(self.live_row.jti, self.live["jti"])
        self.assertEqual(self.blacklist_row.token_id, self.revoked_row.pk)
        self.assertFalse(BlacklistedToken.objects.filter(token=self.live_row).exists())

    def test_nothing_can_be_deleted(self):
        before = self.counts()

        for model in MODELS:
            with self.subTest(model=model):
                url = self.url(model, "delete", self.rows[model].pk)

                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)

        self.assertEqual(self.counts(), before)

    def test_bulk_actions_do_nothing(self):
        before = self.counts()

        for model in MODELS:
            for action in ("delete_selected", "export_data"):
                with self.subTest(model=model, action=action):
                    response = self.client.post(
                        self.url(model, "changelist"),
                        {"action": action, ACTION_CHECKBOX_NAME: [self.rows[model].pk], "index": "0", "post": "yes"},
                    )

                    # The list again: no confirmation page, no download.
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("cl", response.context)
                    self.assertNotIn("attachment", response.get("Content-Disposition", ""))
        self.assertEqual(self.counts(), before)

    def test_a_refused_write_is_not_parked_for_confirmation(self):
        # With the typed confirmation on, an allowed write waits in the session for its confirmation word.
        for model in MODELS:
            self.client.post(self.url(model, "change", self.rows[model].pk), self._submission(model))
            self.client.post(self.url(model, "delete", self.rows[model].pk), {"post": "yes"})

        self.assertEqual([key for key in self.client.session.keys() if key.startswith(SESSION_KEY_PREFIX)], [])

    def test_the_confirmation_page_does_not_carry_out_a_delete(self):
        # Nothing in the admin parks a delete for these pages, so plant one: replaying it still hits the permission.
        session = self.client.session
        session[PENDING_KEY] = {
            "token": "planted",
            "action": "delete",
            "object_id": str(self.blacklist_row.pk),
            "object_repr": str(self.blacklist_row),
            "form_url": "",
            "post_data": {"post": ["yes"]},
            "file_keys": {},
            "diff": [],
        }
        session.save()

        response = self.client.post(
            self.url("blacklistedtoken", "confirm_change"),
            {"token": "planted", "confirmation_word": str(BlacklistedToken._meta.verbose_name)},
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(BlacklistedToken.objects.filter(pk=self.blacklist_row.pk).exists())

    def test_a_revoked_refresh_token_stays_revoked(self):
        """The point of it all: no route through the admin un-revokes a token."""
        self.client.post(self.url("blacklistedtoken", "delete", self.blacklist_row.pk), {"post": "yes"})
        self.client.post(
            self.url("blacklistedtoken", "changelist"),
            {"action": "delete_selected", ACTION_CHECKBOX_NAME: [self.blacklist_row.pk], "post": "yes"},
        )

        api = APIClient()
        revoked = api.post("/authn/refresh/", {"refresh": str(self.revoked)}, format="json")
        live = api.post("/authn/refresh/", {"refresh": str(self.live)}, format="json")

        self.assertEqual(revoked.status_code, 401)
        self.assertEqual(live.status_code, 200)  # the same request for a token that was never revoked
        self.assertTrue(BlacklistedToken.objects.filter(token=self.revoked_row).exists())
