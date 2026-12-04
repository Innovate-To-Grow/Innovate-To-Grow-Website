"""The confirmation page's own view-permission re-check and the replay of held secrets and uploads once confirmed."""

from unittest.mock import MagicMock, patch

from django.contrib import admin
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseRedirect
from django.test import RequestFactory, TestCase, override_settings

from apps.cms.models import CMSEmbedAllowedHost
from apps.core.admin.confirmation.pending import EXPIRED_PENDING_ERROR, EXPIRED_UPLOAD_ERROR

SUPER_CHANGEFORM = "django.contrib.admin.options.ModelAdmin.changeform_view"


def _request(factory, method="get", data=None):
    request = getattr(factory, method)("/admin/cms/cmsembedallowedhost/confirm-change/", data or {})
    request.session = SessionStore()
    request._messages = FallbackStorage(request)
    request.user = MagicMock(is_superuser=True, is_active=True, is_staff=True)
    return request


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class ConfirmedReplayTest(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()
        self.admin = admin.site._registry[CMSEmbedAllowedHost]
        self.host = CMSEmbedAllowedHost.objects.create(hostname="old.example.com", is_active=True)

    def _pending(self, **extra):
        return {
            "token": "tok",
            "action": "change",
            "object_id": str(self.host.pk),
            "object_repr": str(self.host),
            "form_url": "",
            "post_data": {"hostname": ["new.example.com"]},
            "file_keys": {},
            "secret_key": "",
            "diff": [],
            **extra,
        }

    def _stash(self, request, pending):
        request.session[self.admin._session_key()] = pending

    def test_an_admin_without_view_permission_cannot_open_the_confirmation(self):
        request = _request(self.factory)
        self._stash(request, self._pending(diff=[{"field": "hostname", "old_value": "old", "new_value": "new"}]))

        with patch.object(self.admin, "has_view_permission", return_value=False), self.assertRaises(PermissionDenied):
            self.admin._confirm_change_view(request)

        self.assertIn(self.admin._session_key(), request.session)

    def test_held_secrets_are_merged_back_and_removed_from_the_cache(self):
        cache.set("secret-slot", {"api_token": ["s3cr3t"]})
        request = _request(self.factory, "post")
        seen = {}

        def replay(view_self, req, object_id, form_url, extra_context):
            seen.update(post=req.POST.copy(), path=req.path)
            return HttpResponseRedirect("/done/")

        self._stash(request, self._pending(secret_key="secret-slot"))
        with patch(SUPER_CHANGEFORM, autospec=True, side_effect=replay):
            response = self.admin._do_confirmed_save(request, self._pending(secret_key="secret-slot"))

        self.assertEqual(response.url, "/done/")
        self.assertEqual(seen["post"].getlist("api_token"), ["s3cr3t"])
        self.assertEqual(seen["post"]["hostname"], "new.example.com")
        self.assertIn(str(self.host.pk), seen["path"])
        self.assertIsNone(cache.get("secret-slot"))
        self.assertNotIn(self.admin._session_key(), request.session)
        self.assertEqual(request.path, "/admin/cms/cmsembedallowedhost/confirm-change/")

    def test_expired_secrets_refuse_the_save_and_discard_the_pending_change(self):
        request = _request(self.factory, "post")
        pending = self._pending(secret_key="secret-gone")
        self._stash(request, pending)

        with patch(SUPER_CHANGEFORM) as replay:
            response = self.admin._do_confirmed_save(request, pending)

        replay.assert_not_called()
        self.assertIsInstance(response, HttpResponseRedirect)
        self.assertIn(str(self.host.pk), response.url)
        self.assertIn(EXPIRED_PENDING_ERROR, [str(m) for m in get_messages(request)])
        self.assertNotIn(self.admin._session_key(), request.session)

    def test_an_expired_upload_refuses_the_save(self):
        request = _request(self.factory, "post")
        pending = self._pending(file_keys={"logo": "upload-gone"})
        self._stash(request, pending)

        with patch(SUPER_CHANGEFORM) as replay:
            response = self.admin._do_confirmed_save(request, pending)

        replay.assert_not_called()
        self.assertIsInstance(response, HttpResponseRedirect)
        self.assertIn(EXPIRED_UPLOAD_ERROR, [str(m) for m in get_messages(request)])
        self.assertNotIn(self.admin._session_key(), request.session)

    def test_a_held_upload_is_replayed_once(self):
        cache.set("upload-slot", {"name": "logo.png", "content": b"PNG", "content_type": "image/png"})
        request = _request(self.factory, "post")
        seen = {}

        def replay(view_self, req, *args):
            seen["file"] = req.FILES["logo"].read()
            return HttpResponse("form errors")

        pending = self._pending(file_keys={"logo": "upload-slot"})
        self._stash(request, pending)
        with patch(SUPER_CHANGEFORM, autospec=True, side_effect=replay):
            response = self.admin._do_confirmed_save(request, pending)

        self.assertEqual(seen["file"], b"PNG")
        self.assertIsNone(cache.get("upload-slot"))
        # A non-redirect (form re-rendered with errors) keeps the pending change for another try.
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.admin._session_key(), request.session)

    def test_a_failed_delete_keeps_the_pending_change(self):
        request = _request(self.factory, "post")
        pending = self._pending(action="delete", post_data={"post": ["yes"]})
        self._stash(request, pending)

        with patch("django.contrib.admin.options.ModelAdmin.delete_view", return_value=HttpResponse("nope")):
            response = self.admin._do_confirmed_delete(request, pending)

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.admin._session_key(), request.session)
        self.assertTrue(CMSEmbedAllowedHost.objects.filter(pk=self.host.pk).exists())
