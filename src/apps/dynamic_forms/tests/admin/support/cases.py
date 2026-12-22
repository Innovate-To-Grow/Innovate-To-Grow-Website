"""The base case of the admin tests: an owner Admin (every capability on the forms they create) logged in, files in
memory, no typed confirmation (as in CI), plus URL and message helpers."""

import json
import re

from django import forms
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.tests.helpers import use_in_memory_storage

from .factories import admin_user


def form_url(name, form=None):
    """``admin:dynamic_forms_dynamicform_<name>`` (with the form's pk for object pages)."""
    args = [form.pk] if form is not None else []
    return reverse(f"admin:dynamic_forms_dynamicform_{name}", args=args)


def response_url(name, *args):
    return reverse(f"admin:dynamic_forms_dynamicformresponse_{name}", args=list(args))


def builder_config(page) -> dict:
    """``window.DYNAMIC_FORM_BUILDER`` as rendered on a builder page."""
    match = re.search(r"window\.DYNAMIC_FORM_BUILDER = (.*?);</script>", page.content.decode(), re.S)
    return json.loads(match.group(1))


def _field_data(name, field, value) -> dict:
    if isinstance(field.widget, forms.MultiWidget):
        parts = value if isinstance(value, list) else field.widget.decompress(value)
        return {f"{name}_{index}": "" if part is None else str(part) for index, part in enumerate(parts)}
    if isinstance(field, forms.BooleanField):
        return {name: "on"} if value else {}
    return {name: "" if value is None else value}


def _rendered(html: str, name: str, field) -> bool:
    """Whether the page has an input for ``name`` (a browser posts only what is rendered)."""
    posted = f"{name}_0" if isinstance(field.widget, forms.MultiWidget) else name
    return f'name="{posted}"' in html


def builder_data(page, items=None, **overrides) -> dict:
    """The POST a builder page would send unchanged (``items`` replaces the questions; ``overrides`` set fields).

    Only the fields the page renders are posted, as a browser would."""
    form = page.context["adminform"].form
    html = page.content.decode()
    data = {}
    for name, field in form.fields.items():
        if _rendered(html, name, field):
            data.update(_field_data(name, field, form[name].value()))
    data["draft_schema"] = page.context["builder_schema_text"] if items is None else json.dumps({"items": items})
    data["draft_revision"] = str(page.context["builder_revision"])
    data["_continue"] = "1"
    for key, value in overrides.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return data


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class AdminCase(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.storage = use_in_memory_storage(self)
        self.owner = admin_user("Olivia")
        self.client.force_login(self.owner)

    def login(self, user):
        self.client.force_login(user)
        return user

    def messages_of(self, response) -> list[str]:
        return [str(message) for message in get_messages(response.wsgi_request)]

    def audit_actions(self, form=None) -> list[str]:
        events = DynamicFormAuditEvent.objects.order_by("created_at")
        if form is not None:
            events = events.filter(form_ref=form.pk)
        return list(events.values_list("action", flat=True))
