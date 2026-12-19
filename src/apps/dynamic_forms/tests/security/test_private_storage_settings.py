"""Respondent files and exports stay private in production: the ``dynamic_form_files`` alias lives on the private
bucket with signed URLs and no caching, and the task role may only touch the key prefix ``storage.py`` generates."""

from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from apps.core.tests.project.config.production.test_prod_cache import PROD_ENV, reload_prod_settings
from apps.dynamic_forms.storage import KEY_PREFIX, STORAGE_ALIAS

TEMPLATE = settings.BASE_DIR.parent / "aws" / "ecs" / "private-exports.yaml"


class ProductionFormStorageTests(SimpleTestCase):
    def test_the_alias_uses_the_private_bucket_with_signed_urls(self):
        with patch.dict("os.environ", PROD_ENV, clear=True):
            prod_settings = reload_prod_settings()
        alias = prod_settings.STORAGES[STORAGE_ALIAS]
        options = alias["OPTIONS"]
        self.assertEqual(alias["BACKEND"], "storages.backends.s3boto3.S3Boto3Storage")
        self.assertEqual(options["bucket_name"], PROD_ENV["AWS_PRIVATE_EXPORT_BUCKET_NAME"])
        self.assertNotEqual(options["bucket_name"], prod_settings.AWS_STORAGE_BUCKET_NAME)
        self.assertTrue(options["querystring_auth"])
        self.assertIsNone(options["custom_domain"])
        self.assertFalse(options["file_overwrite"])
        self.assertEqual(options["object_parameters"], {"CacheControl": "private, no-store"})
        # Keys already start with "dynamic_forms/"; a location would nest them outside the granted prefix.
        self.assertNotIn("location", options)

    def test_the_task_role_is_granted_the_generated_key_prefix(self):
        template = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn(f'Fn::Sub: "${{ExportBucket.Arn}}/{KEY_PREFIX}/*"', template)
