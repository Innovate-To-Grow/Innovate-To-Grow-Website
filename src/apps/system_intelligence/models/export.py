"""Migration compatibility shim for the removed ``SystemIntelligenceExport`` model.

The admin chat and its exports were removed; migrations ``0001`` and ``0009`` still reference these callables.
"""

from django.core.files.storage import storages


def _export_upload_to(instance, filename):
    return f"system_intelligence_exports/{instance.id}/{filename}"


def private_export_storage():
    return storages["system_intelligence_exports"]
