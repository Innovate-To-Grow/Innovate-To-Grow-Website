"""Action-request lookup: only the chat owner, while still an Admin, may act; CMS preview source order."""

from types import SimpleNamespace

from django.core.cache import cache
from django.core.exceptions import PermissionDenied

from apps.event.tests.helpers import make_member, make_superuser
from apps.system_intelligence.admin.actions.lookup import _cms_preview_page, _get_user_action_request
from apps.system_intelligence.models import ChatConversation, SystemIntelligenceActionRequest
from apps.system_intelligence.tests.admin.base import SystemIntelligenceAdminBase

CMS = SystemIntelligenceActionRequest.ACTION_CMS_PAGE_UPDATE


class _ActionCase(SystemIntelligenceAdminBase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def make_action(self, conversation=None, **fields):
        fields.setdefault("action_type", SystemIntelligenceActionRequest.ACTION_DB_UPDATE)
        return SystemIntelligenceActionRequest.objects.create(
            conversation=conversation or self.conversation,
            created_by=(conversation or self.conversation).created_by,
            target_app_label="cms",
            title="Change",
            **fields,
        )

    def lookup(self, user, action_id):
        return _get_user_action_request(SimpleNamespace(user=user), action_id)


class ActionLookupAccessTests(_ActionCase):
    def test_owner_admin_gets_the_action(self):
        action = self.make_action()
        self.assertEqual(self.lookup(self.admin_user, action.pk), action)

    def test_another_admins_action_is_not_found(self):
        other = make_superuser(email="other-super@example.com")
        foreign = self.make_action(ChatConversation.objects.create(created_by=other))
        with self.assertRaisesMessage(PermissionDenied, "Action request not found."):
            self.lookup(self.admin_user, foreign.pk)

    def test_owner_who_is_no_longer_an_admin_is_denied(self):
        member = make_member(email="former-admin@example.com")
        action = self.make_action(ChatConversation.objects.create(created_by=member))
        with self.assertRaisesMessage(PermissionDenied, "Action request not found."):
            self.lookup(member, action.pk)


class CmsPreviewSourceTests(_ActionCase):
    def test_cached_preview_wins_over_stored_payload(self):
        action = self.make_action(action_type=CMS, preview_token="tok", payload={"page": {"title": "Stored"}})
        cache.set("cms:preview:tok", {"title": "Cached"})
        self.assertEqual(_cms_preview_page(action), {"title": "Cached"})

    def test_expired_or_malformed_cache_falls_back_to_payload_page(self):
        action = self.make_action(action_type=CMS, preview_token="tok", payload={"page": {"title": "Stored"}})
        self.assertEqual(_cms_preview_page(action), {"title": "Stored"})
        cache.set("cms:preview:tok", "not a dict")
        self.assertEqual(_cms_preview_page(action), {"title": "Stored"})

    def test_payload_without_a_page_dict_has_no_preview(self):
        for payload in ([], {"page": "x"}, {}):
            with self.subTest(payload=payload):
                action = self.make_action(action_type=CMS, payload=payload)
                self.assertIsNone(_cms_preview_page(action))
