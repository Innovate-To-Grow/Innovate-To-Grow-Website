"""Tests for BaseModelAdmin / ReadOnlyModelAdmin and the LogEntry admin."""

from unittest.mock import MagicMock, patch

from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.admin.sites import AdminSite
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase, override_settings

from apps.authn.models import Member
from apps.core.admin.common.base import AppAccessInlineMixin, BaseModelAdmin, ReadOnlyModelAdmin
from apps.core.admin.registrations.log_entry import LogEntryAdmin
from apps.event.tests.helpers import make_superuser


class BaseModelAdminPermissionTest(TestCase):
    """BaseModelAdmin grants every model to every Admin (an active staff member) and nothing to anyone else, whatever
    Django codename permissions the member holds. LogEntry's app label is "admin"."""

    def setUp(self):
        self.admin = BaseModelAdmin(LogEntry, AdminSite())
        self.request = MagicMock()

    def _member(self, **kwargs):
        return Member.objects.create_user(password="testpass123", **kwargs)

    def _all_checks(self):
        return [
            self.admin.has_module_permission(self.request),
            self.admin.has_view_permission(self.request),
            self.admin.has_add_permission(self.request),
            self.admin.has_change_permission(self.request),
            self.admin.has_delete_permission(self.request),
        ]

    def test_an_admin_is_allowed(self):
        self.request.user = self._member(is_staff=True)
        self.assertEqual(self._all_checks(), [True] * 5)

    def test_a_member_who_is_not_staff_is_denied(self):
        self.request.user = self._member(is_staff=False)
        self.assertEqual(self._all_checks(), [False] * 5)

    def test_an_inactive_admin_is_denied(self):
        self.request.user = self._member(is_staff=True, is_active=False)
        self.assertEqual(self._all_checks(), [False] * 5)


class ReadOnlyModelAdminTest(TestCase):
    def setUp(self):
        self.admin = LogEntryAdmin(LogEntry, AdminSite())

    def test_is_read_only_admin(self):
        self.assertIsInstance(self.admin, ReadOnlyModelAdmin)

    def test_get_actions_removes_delete_selected(self):
        """ReadOnlyModelAdmin.get_actions strips delete_selected when present."""
        request = MagicMock()
        request.user = make_superuser()
        # Force the parent chain to return a dict that includes delete_selected so
        # the `del actions["delete_selected"]` branch executes.
        with patch(
            "apps.core.admin.common.base.BaseModelAdmin.get_actions",
            return_value={"delete_selected": ("f", "delete_selected", "Delete"), "export_data": ("g", "x", "y")},
        ):
            actions = self.admin.get_actions(request)
        self.assertNotIn("delete_selected", actions)
        self.assertIn("export_data", actions)

    def test_permission_methods_all_false(self):
        request = MagicMock()
        self.assertFalse(self.admin.has_add_permission(request))
        self.assertFalse(self.admin.has_change_permission(request))
        self.assertFalse(self.admin.has_delete_permission(request))

    def test_list_actions_have_no_typed_confirmation_by_default(self):
        with override_settings(ADMIN_REQUIRE_CONFIRMATION=True):
            self.assertTrue(self.admin.action_confirmation_off(MagicMock()))

    def test_a_page_can_keep_the_typed_confirmation_for_its_list_action_only(self):
        class AsksFirst(LogEntryAdmin):
            require_action_confirmation = True

        page = AsksFirst(LogEntry, AdminSite())

        with override_settings(ADMIN_REQUIRE_CONFIRMATION=True):
            self.assertFalse(page.action_confirmation_off(MagicMock()))
        with override_settings(ADMIN_REQUIRE_CONFIRMATION=False):  # the site's switch still rules
            self.assertTrue(page.action_confirmation_off(MagicMock()))
        self.assertTrue(page._should_skip_confirmation(MagicMock()))  # add / change / delete are never held


class LogEntryAdminTest(TestCase):
    def setUp(self):
        self.admin = LogEntryAdmin(LogEntry, AdminSite())

    def test_action_flag_display_returns_human_label(self):
        user = make_superuser()
        entry = LogEntry.objects.create(
            user=user,
            content_type=ContentType.objects.get_for_model(LogEntry),
            object_id="1",
            object_repr="Some object",
            action_flag=ADDITION,
            change_message="added",
        )
        self.assertEqual(self.admin.action_flag_display(entry), entry.get_action_flag_display())
        self.assertEqual(self.admin.action_flag_display(entry), "Addition")


class AppAccessInlineMixinTest(TestCase):
    """Inlines follow the same rule as BaseModelAdmin: every Admin may use them, nobody else may."""

    class _Inline(AppAccessInlineMixin):
        opts = LogEntry._meta

    def setUp(self):
        self.inline = self._Inline()
        self.request = MagicMock()

    def _checks(self):
        return [
            self.inline.has_view_permission(self.request),
            self.inline.has_add_permission(self.request, None),
            self.inline.has_change_permission(self.request, None),
            self.inline.has_delete_permission(self.request, None),
        ]

    def test_an_admin_is_allowed(self):
        self.request.user = Member.objects.create_user(password="testpass123", is_staff=True)
        self.assertEqual(self._checks(), [True] * 4)

    def test_a_member_who_is_not_staff_is_denied(self):
        self.request.user = Member.objects.create_user(password="testpass123", is_staff=False)
        self.assertEqual(self._checks(), [False] * 4)
