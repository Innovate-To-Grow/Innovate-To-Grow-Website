"""D-4: cms_upload_asset stores a base64 file as a CMS asset through the model's own validation (extension, content
against the extension, SVG hazards), at write access, under MCP's cap. Nothing is fetched from a URL. A rollback
removes the record; the stored file stays in media storage."""

import base64
import hashlib
from unittest.mock import patch

from django.contrib.admin.models import ADDITION, LogEntry
from django.test import override_settings

from apps.cms.admin.cms.cms_asset import CMSAssetAdmin
from apps.cms.models import CMSAsset
from apps.cms.models.media import MAX_ASSET_UPLOAD_BYTES
from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.tools.content.assets import DEFAULT_MAX_BYTES, max_upload_bytes

from ...admin_tools.support import AdminToolTestCase
from ...helpers import decide

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
UNSAFE_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def encoded(content: bytes) -> str:
    return base64.b64encode(content).decode()


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"}})
class UploadAssetTests(AdminToolTestCase):
    access_level = "write"

    def upload(self, content=PNG, filename="logo.png", **extra) -> dict:
        return {"filename": filename, "content_base64": encoded(content), **extra}

    def refused(self, arguments: dict) -> str:
        message = self.fails("cms_upload_asset", arguments)
        self.assertFalse(CMSAsset.objects.exists())
        return message

    def test_an_image_is_stored_as_a_cms_asset_and_logged(self):
        preview, data = self.approved("cms_upload_asset", self.upload(name="Sponsor logo"))
        self.assertEqual(preview["sha256"], hashlib.sha256(PNG).hexdigest())

        asset = CMSAsset.objects.get()
        self.assertEqual((data["id"], data["name"], data["size"]), (str(asset.pk), "Sponsor logo", len(PNG)))
        self.assertEqual((data["extension"], data["is_image"], data["public_url"]), ("png", True, asset.public_url))
        self.assertTrue(data["admin_url"].endswith(f"/admin/cms/cmsasset/{asset.pk}/change/"))
        with asset.file.open("rb") as stored:
            self.assertEqual(stored.read(), PNG)
        self.assertTrue(LogEntry.objects.filter(object_id=str(asset.pk), action_flag=ADDITION).exists())
        call = McpCallLog.objects.latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.PARTIAL)
        self.assertIn("stays in media storage", call.side_effects)
        self.assertEqual(McpChange.objects.get(call=call).operation, "create")

    def test_the_name_defaults_to_the_file_name_and_a_data_url_with_line_breaks_is_read(self):
        text = encoded(b"Room,Time\nA,9am\n")
        lines = "\n".join(text[index : index + 8] for index in range(0, len(text), 8))
        arguments = {"filename": "Schedule 2026.csv", "content_base64": "data:text/csv;base64," + lines}

        _, data = self.approved("cms_upload_asset", arguments)

        self.assertEqual((data["name"], data["extension"], data["is_image"]), ("Schedule 2026", "csv", False))

    def test_public_upload_requires_review_of_the_exact_bytes_before_storage(self):
        info = self.ok("describe_admin_capability", {"operation": "cms_upload_asset"})
        self.assertTrue(info["requires_approval"])
        self.assertFalse(info["conditional_approval"])
        with patch("django.core.files.storage.default_storage.save") as store:
            arguments = self.upload()
            pending = self.ok("cms_upload_asset", arguments)
            self.assertIn("public URL", pending["preview"]["warning"])
            self.assertNotIn(encoded(PNG), str(pending))
            reviewed = decide(pending, self.admin)
            self.assertEqual(reviewed.arguments["content_base64"], "***")
            other = self.ok("cms_upload_asset", self.upload(content=PNG + b"changed"))
            self.assertNotEqual(other["approval_id"], pending["approval_id"])
            with patch.object(CMSAssetAdmin, "has_add_permission", return_value=False):
                self.refused(arguments)
            store.assert_not_called()
        self.assertFalse(CMSAsset.objects.exists())

    def test_files_the_admin_would_refuse_are_refused(self):
        self.assertIn("File type not allowed", self.refused(self.upload(b"plain text", "logo.png")))
        self.assertIn("“exe” is not allowed", self.refused(self.upload(b"MZ\x90\x00", "setup.exe")))
        self.assertIn("I2G Admin refused the file", self.refused(self.upload(UNSAFE_SVG, "logo.svg")))

    def test_bad_arguments_are_refused(self):
        self.assertIn("with its extension", self.refused(self.upload(filename="logo")))
        self.assertIn("with its extension", self.refused({"content_base64": encoded(PNG)}))
        self.assertIn("not valid base64", self.refused({"filename": "logo.png", "content_base64": "not base64!"}))
        self.assertIn("as base64", self.refused({"filename": "logo.png", "content_base64": ""}))
        self.assertIn("as base64", self.refused({"filename": "logo.png", "content_base64": 42}))
        empty = {"filename": "a.txt", "content_base64": "data:text/plain;base64,\n"}
        self.assertIn("The file is empty", self.refused(empty))

    @override_settings(MCP_ASSET_UPLOAD_MAX_BYTES=16)
    def test_files_over_the_cap_are_refused_before_and_after_decoding(self):
        self.assertIn(f"The file has {len(PNG)} bytes", self.refused(self.upload()))
        self.assertIn("The file is too large", self.refused({"filename": "a.png", "content_base64": "A" * 70_000}))
        self.assertIn("in I2G Admin", self.refused(self.upload()))

    def test_the_cap_is_5_mb_and_never_above_the_admins(self):
        self.assertEqual(max_upload_bytes(), DEFAULT_MAX_BYTES)
        with override_settings(MCP_ASSET_UPLOAD_MAX_BYTES=10**9):
            self.assertEqual(max_upload_bytes(), MAX_ASSET_UPLOAD_BYTES)
        with override_settings(MCP_ASSET_UPLOAD_MAX_BYTES=0):
            self.assertEqual(max_upload_bytes(), DEFAULT_MAX_BYTES)

    def test_it_needs_the_admins_add_permission_and_write_access(self):
        with patch.object(CMSAssetAdmin, "has_add_permission", return_value=False):
            self.assertIn("does not allow you to add", self.refused(self.upload()))

        self.grant("read")
        self.refused(self.upload())
