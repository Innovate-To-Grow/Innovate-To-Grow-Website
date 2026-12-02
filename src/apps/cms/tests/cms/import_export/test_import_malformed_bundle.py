"""A hand-edited import bundle with the wrong JSON shapes gets per-page errors, not a server error."""

import json

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authn.models import Member
from apps.cms.models import CMSBlock, CMSPage

IMPORT_URL = "/admin/cms/cmspage/import/"


def _page(slug, **extra):
    return {"slug": slug, "title": slug.title(), "route": f"/{slug}", "status": "draft", **extra}


class MalformedImportBundleTests(TestCase):
    def setUp(self):
        cache.clear()
        admin = Member.objects.create_superuser(password="testpass123", first_name="Import", last_name="Admin")
        self.client = APIClient(raise_request_exception=False)
        self.client.force_login(admin)

    def _post(self, pages, action):
        upload = SimpleUploadedFile(
            "import.json", json.dumps({"version": 1, "pages": pages}).encode(), "application/json"
        )
        response = self.client.post(IMPORT_URL, {"json_file": upload, "action": action}, format="multipart")
        self.assertEqual(response.status_code, 200)
        return response.context["results"]

    def _errors(self, results):
        return [error for result in results for error in result["errors"]]

    def test_null_blocks_count_as_no_blocks(self):
        for action in ("dry_run", "execute"):
            with self.subTest(action=action):
                results = self._post([_page("null-blocks", blocks=None)], action)
                self.assertEqual(self._errors(results), [])
                self.assertEqual(results[0]["block_count"], 0)
        self.assertTrue(CMSPage.objects.filter(slug="null-blocks").exists())

    def test_non_object_page_entries_are_reported_and_the_rest_imported(self):
        results = self._post(["oops", 7, _page("kept")], "execute")
        self.assertEqual(len(results), 3)
        self.assertIn("Page #1: expected a JSON object", results[0]["errors"][0])
        self.assertIn("Page #2: expected a JSON object", results[1]["errors"][0])
        self.assertEqual(results[2]["errors"], [])
        self.assertTrue(CMSPage.objects.filter(slug="kept").exists())

    def test_blocks_that_are_not_a_list_are_reported(self):
        for blocks in ("text", {"block_type": "rich_text"}):
            with self.subTest(blocks=blocks):
                results = self._post([_page("bad-blocks", blocks=blocks)], "dry_run")
                self.assertIn("'blocks' must be a list of block objects.", self._errors(results))

    def test_non_object_and_untyped_blocks_are_reported_without_importing(self):
        blocks = ["stray", None, {"block_type": ["rich_text"], "data": {}}, {"block_type": "rich_text", "data": None}]
        results = self._post([_page("bad-entries", blocks=blocks)], "execute")
        errors = self._errors(results)
        self.assertIn("Block #1: expected a JSON object.", errors)
        self.assertIn("Block #2: expected a JSON object.", errors)
        self.assertTrue(any(error.startswith("Block #3: unknown type") for error in errors), errors)
        self.assertTrue(any(error.startswith("Block #4 (rich_text)") for error in errors), errors)
        self.assertFalse(CMSPage.objects.filter(slug="bad-entries").exists())

    def test_page_fields_of_the_wrong_type_are_reported(self):
        results = self._post([_page("typed", route={"path": "/typed"}), _page("titled", title=["T"])], "execute")
        self.assertIn("'route' must be text.", results[0]["errors"])
        self.assertIn("'title' must be text.", results[1]["errors"])
        self.assertFalse(CMSPage.objects.filter(slug__in=["typed", "titled"]).exists())

    def test_a_valid_bundle_still_imports_its_blocks(self):
        blocks = [{"block_type": "rich_text", "data": {"body_html": "<p>Hi</p>"}}]
        results = self._post([_page("valid", blocks=blocks)], "execute")
        self.assertEqual(self._errors(results), [])
        self.assertEqual(CMSBlock.objects.filter(page__slug="valid").count(), 1)
