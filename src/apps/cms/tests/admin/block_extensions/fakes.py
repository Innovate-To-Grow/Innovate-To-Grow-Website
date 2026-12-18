"""Stand-ins for the block extension of the dynamic forms app, so cms tests never depend on that app.

``registered_extensions(...)`` swaps the whole registry for the duration of a ``with`` block (or a test via
``enterContext``) and restores the real one afterwards, whatever the dynamic forms app registered at start-up.
"""

from contextlib import contextmanager
from unittest.mock import patch

from django.core.exceptions import ValidationError

from apps.cms.models.content.cms.block_types import extensions
from apps.cms.models.content.cms.block_types.extensions import BlockExtension

MISSING_FORM = (
    "No dynamic form found with slug '{slug}'. Create it under CMS > Dynamic Forms first, "
    "or import it before importing this page."
)


def picker_context(slugs):
    """An editor context shaped like the one the dynamic forms app builds."""
    return {
        "forms": [
            {
                "slug": slug,
                "title": slug.replace("-", " ").title(),
                "status": "open",
                "status_label": "Open",
                "change_url": f"/admin/dynamic_forms/dynamicform/{slug}/change/",
                "responses_url": None,
                "preview_url": None,
            }
            for slug in slugs
        ],
        "add_url": "/admin/dynamic_forms/dynamicform/add/",
        "options_url": "/admin/dynamic_forms/dynamicform/picker-options/",
    }


class FakeDynamicFormExtension:
    """Knows a fixed set of form slugs and records what cms hands it."""

    def __init__(self, slugs=("apply",), *, normalize=None):
        self.slugs = set(slugs)
        self.validated = []
        self.context_requests = []
        self.extension = BlockExtension(
            block_type="dynamic_form",
            validate=self.validate,
            normalize=normalize,
            editor_context=self.editor_context,
        )

    def validate(self, data):
        self.validated.append(data)
        if data["form_slug"] not in self.slugs:
            raise ValidationError(MISSING_FORM.format(slug=data["form_slug"]))

    def editor_context(self, request):
        self.context_requests.append(request)
        return picker_context(sorted(self.slugs))


@contextmanager
def registered_extensions(*items):
    """Only ``items`` (BlockExtension instances) are registered inside the block."""
    with patch.dict(extensions._REGISTRY, {item.block_type: item for item in items}, clear=True):
        yield
