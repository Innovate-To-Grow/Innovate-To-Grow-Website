"""The JWT token pages (Outstanding / Blacklisted Tokens) are the project's view-only admins, not SimpleJWT's own.

SimpleJWT's page for Blacklisted Tokens let any Admin add, change and delete rows, and deleting a row revives a revoked
refresh token. These tests pin who is registered and what the permission methods answer.
"""

from types import SimpleNamespace

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.authn.admin import BlacklistedTokenAdmin, OutstandingTokenAdmin
from apps.core.admin import ReadOnlyModelAdmin

PAGES = ((OutstandingToken, OutstandingTokenAdmin), (BlacklistedToken, BlacklistedTokenAdmin))
# Who is asking, and whether they are an Admin (an active staff member).
USERS = (
    ("Admin", SimpleNamespace(is_authenticated=True, is_active=True, is_staff=True), True),
    ("inactive Admin", SimpleNamespace(is_authenticated=True, is_active=False, is_staff=True), False),
    ("regular member", SimpleNamespace(is_authenticated=True, is_active=True, is_staff=False), False),
    ("anonymous", AnonymousUser(), False),
)


def _request(user):
    request = RequestFactory().get("/admin/token_blacklist/")
    request.user = user
    return request


def _token_blacklist_sidebar_entry():
    section = next(s for s in settings.UNFOLD["SIDEBAR"]["navigation"] if s["title"] == "Developer Tools")
    return next(item for item in section["items"] if item["title"] == "Token Blacklist")


class TokenAdminRegistrationTests(SimpleTestCase):
    def test_each_model_is_registered_with_the_project_read_only_admin(self):
        # Not SimpleJWT's: ``apps.authn`` loads before ``token_blacklist`` in INSTALLED_APPS, so this also guards the
        # load order (``token_blacklist.py`` imports SimpleJWT's admin first so there is something to replace).
        for model, admin_class in PAGES:
            with self.subTest(model=model.__name__):
                registered = admin.site._registry[model]

                self.assertIs(type(registered), admin_class)
                self.assertIsInstance(registered, ReadOnlyModelAdmin)

    def test_viewing_is_all_anyone_may_do(self):
        for model, _admin_class in PAGES:
            model_admin = admin.site._registry[model]
            for label, user, is_admin in USERS:
                request = _request(user)
                with self.subTest(model=model.__name__, user=label):
                    self.assertIs(model_admin.has_view_permission(request), is_admin)
                    self.assertIs(model_admin.has_module_permission(request), is_admin)
                    # Not even an Admin: no add, no change (of a row or in general), no delete.
                    self.assertFalse(model_admin.has_add_permission(request))
                    self.assertFalse(model_admin.has_change_permission(request))
                    self.assertFalse(model_admin.has_change_permission(request, object()))
                    self.assertFalse(model_admin.has_delete_permission(request))
                    self.assertFalse(model_admin.has_delete_permission(request, object()))

    def test_the_page_is_open_to_exactly_who_the_sidebar_shows_it_to(self):
        entry = _token_blacklist_sidebar_entry()
        for model, _admin_class in PAGES:
            model_admin = admin.site._registry[model]
            for label, user, _is_admin in USERS:
                request = _request(user)
                with self.subTest(model=model.__name__, user=label):
                    self.assertIs(model_admin.has_view_permission(request), entry["permission"](request))

    def test_no_bulk_action_is_offered(self):
        # Not "Delete selected", and not the "Export selected data" every ``BaseModelAdmin`` would otherwise add.
        request = _request(USERS[0][1])
        for model, _admin_class in PAGES:
            with self.subTest(model=model.__name__):
                self.assertEqual(dict(admin.site._registry[model].get_actions(request)), {})
