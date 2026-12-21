"""Records show what a CMS block needs from an asset (F-05) and the Site Settings design tokens (F-10)."""

import shutil
import tempfile
from unittest import mock

from botocore.exceptions import ClientError
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.cms.models import CMSAsset, SiteSettings
from apps.mcp_server.services.tools.admin.bridge.fields import is_name_denied

from ..support import AdminToolTestCase


class AssetFieldTests(AdminToolTestCase):
    access_level = "read"

    def setUp(self):
        super().setUp()
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media = override_settings(MEDIA_ROOT=media_root)
        media.enable()
        self.addCleanup(media.disable)
        self.logo = CMSAsset.objects.create(name="Logo", file=SimpleUploadedFile("logo.PNG", b"\x89PNG-bytes"))
        self.guide = CMSAsset.objects.create(name="Guide", file=SimpleUploadedFile("guide.pdf", b"%PDF-1.4"))

    def test_get_record_shows_an_assets_url_type_and_size(self):
        data = self.ok("get_record", {"model": "cms.CMSAsset", "pk": str(self.logo.pk)})
        record = data["record"]
        self.assertEqual(record["public_url"], self.logo.public_url)
        self.assertTrue(record["public_url"])
        self.assertEqual((record["extension"], record["is_image"], record["size"]), ("png", True, 10))
        self.assertNotIn("file", record)

    def test_search_rows_show_url_and_type_without_a_storage_request(self):
        with mock.patch.object(FileSystemStorage, "size", side_effect=AssertionError("a search reads no size")):
            rows = self.ok("search_records", {"model": "cms.CMSAsset", "ordering": ["name"]})["results"]
        self.assertEqual(
            [(row["repr"], row["extension"], row["is_image"]) for row in rows],
            [("Guide", "pdf", False), ("Logo", "png", True)],
        )
        self.assertEqual(rows[1]["public_url"], self.logo.public_url)
        self.assertNotIn("size", rows[0])

    def test_a_storage_error_only_hides_the_size(self):
        forbidden = ClientError({"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadObject")
        with mock.patch.object(FileSystemStorage, "size", side_effect=forbidden):
            record = self.ok("get_record", {"model": "cms.CMSAsset", "pk": str(self.guide.pk)})["record"]
        self.assertIsNone(record["size"])
        self.assertEqual(record["extension"], "pdf")
        CMSAsset.objects.filter(pk=self.guide.pk).update(file="")
        record = self.ok("get_record", {"model": "cms.CMSAsset", "pk": str(self.guide.pk)})["record"]
        self.assertEqual((record["public_url"], record["extension"], record["size"]), ("", "", None))


class DesignTokenTests(AdminToolTestCase):
    access_level = "write"

    def test_site_settings_show_their_design_tokens_and_write_them_only_through_the_token_fields(self):
        settings = SiteSettings.load()
        settings.design_tokens["colors"]["primary"] = "#123456"
        settings.save()
        record = self.ok("get_record", {"model": "cms.SiteSettings", "pk": str(settings.pk)})["record"]
        self.assertEqual(record["design_tokens"]["colors"]["primary"], "#123456")
        rows = self.ok("search_records", {"model": "cms.SiteSettings", "fields": ["design_tokens"]})["results"]
        self.assertEqual(rows[0]["design_tokens"]["colors"]["primary"], "#123456")
        arguments = {"model": "cms.SiteSettings", "pk": str(settings.pk)}
        message = self.fails("update_record", {**arguments, "values": {"design_tokens": {"colors": {}}}})
        self.assertIn("cannot be written over MCP", message)
        # The allow is by model and name, for reads only: another "token" name stays hidden.
        self.assertFalse(is_name_denied(SiteSettings, "design_tokens"))
        self.assertTrue(is_name_denied(SiteSettings, "design_tokens", write=True))
        self.assertTrue(is_name_denied(CMSAsset, "design_tokens"))
