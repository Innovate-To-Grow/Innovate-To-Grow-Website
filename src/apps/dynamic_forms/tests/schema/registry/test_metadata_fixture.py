"""Drift guard: the checked-in JSON copy of ``builder_metadata()`` that the builder's vitest tests read must be current.

Regenerate it after a registry change (field types, config keys, checks, limits) with:

    DYNAMIC_FORMS_WRITE_METADATA_FIXTURE=1 python manage.py test \
        apps.dynamic_forms.tests.schema.registry.test_metadata_fixture

then run the vitest drift test (pages/src/__tests__/core/admin/dynamicFormsRegistry/) and update the builder's
client-side rules (static/dynamic_forms/js/builder/validate.js) if it fails.
"""

import json
import os
import unittest
from pathlib import Path

from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import builder_metadata

REPO_ROOT = Path(__file__).resolve().parents[6]
FIXTURE = REPO_ROOT / "pages/src/__tests__/core/admin/dynamicFormsRegistry/builder-metadata.json"
WRITE_FLAG = "DYNAMIC_FORMS_WRITE_METADATA_FIXTURE"
REGENERATE = (
    f"{FIXTURE.relative_to(REPO_ROOT)} is out of date with builder_metadata(). Regenerate it from src/ with "
    f"`{WRITE_FLAG}=1 python manage.py test apps.dynamic_forms.tests.schema.registry.test_metadata_fixture`, "
    "then run the builder's vitest drift test and update validate.js if its rules no longer agree."
)


def current_metadata() -> dict:
    """``builder_metadata()`` as the browser receives it (through JSON)."""
    return json.loads(json.dumps(builder_metadata()))


def render_fixture(metadata: dict) -> str:
    return json.dumps(metadata, indent=2, ensure_ascii=False) + "\n"


@unittest.skipUnless((REPO_ROOT / "pages").is_dir(), "the frontend sources are not part of this checkout")
class BuilderMetadataFixtureTests(SimpleTestCase):
    def test_the_checked_in_fixture_matches_builder_metadata(self):
        metadata = current_metadata()
        if os.environ.get(WRITE_FLAG) == "1":
            FIXTURE.write_text(render_fixture(metadata), encoding="utf-8")
        self.assertTrue(FIXTURE.is_file(), REGENERATE)
        stored = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(stored, metadata, REGENERATE)

    def test_every_check_is_described_for_the_client(self):
        for field_type in current_metadata()["field_types"]:
            for check in field_type["checks"]:
                with self.subTest(type=field_type["type"], rule=check.get("rule")):
                    self.assertNotEqual(check.get("rule"), "custom", "Describe the check with @describe_check.")
                    self.assertTrue(check.get("message"))
