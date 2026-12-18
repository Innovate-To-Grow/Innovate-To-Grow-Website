"""Keep test files in memory: dynamic form uploads and exports must never land in src/private_form_files."""

from unittest.mock import patch

from django.core.files.storage import InMemoryStorage

from apps.dynamic_forms.models import DynamicFormExport, DynamicFormUpload


def use_in_memory_storage(test_case) -> InMemoryStorage:
    """Point the upload and export ``file`` fields (and ``private_form_storage()``) at one ``InMemoryStorage`` for
    the rest of ``test_case`` (call from ``setUp``). Returns the storage."""
    storage = InMemoryStorage()
    test_case.enterContext(patch.object(DynamicFormUpload._meta.get_field("file"), "storage", storage))
    test_case.enterContext(patch.object(DynamicFormExport._meta.get_field("file"), "storage", storage))
    test_case.enterContext(patch("apps.dynamic_forms.storage.private_form_storage", return_value=storage))
    return storage
