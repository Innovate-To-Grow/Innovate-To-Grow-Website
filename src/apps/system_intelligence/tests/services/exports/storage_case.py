"""Shared fixture for export-storage tests: legacy and private storages are both in memory."""

from unittest.mock import patch

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.test import TestCase

from apps.event.tests.helpers import make_admin
from apps.system_intelligence.models import ChatConversation, SystemIntelligenceExport

EXPORTS = "apps.system_intelligence.services.tools.exports"


class ExportStorageTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.legacy = InMemoryStorage()
        self.private = InMemoryStorage()
        self.user = make_admin()
        self.chat = ChatConversation.objects.create(created_by=self.user)
        self.enterContext(patch(f"{EXPORTS}.migration.default_storage", self.legacy))
        self.enterContext(
            patch(
                "apps.system_intelligence.management.commands.system_intelligence_exports.default_storage", self.legacy
            )
        )
        for module in ("cleanup", "migration"):
            self.enterContext(patch(f"{EXPORTS}.{module}.private_export_storage", return_value=self.private))
        self.enterContext(patch.object(SystemIntelligenceExport._meta.get_field("file"), "storage", self.legacy))
        self.enterContext(
            patch.object(SystemIntelligenceExport._meta.get_field("private_file"), "storage", self.private)
        )

    def make_export(self, *, content=b"spreadsheet", key=None, store=True):
        export = SystemIntelligenceExport(
            conversation=self.chat, created_by=self.user, filename="members.xlsx", model_label="authn.Member"
        )
        key = key or f"system_intelligence_exports/{export.pk}/{export.filename}"
        if store:
            self.legacy.save(key, ContentFile(content))
        export.file = key
        export.save()
        return export, key
