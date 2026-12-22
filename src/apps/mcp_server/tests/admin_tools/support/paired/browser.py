"""Encode the fields actually rendered by Django. Keep the browser driver independent of the MCP encoder."""

import base64
import json

from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse


def field_inputs(form, overrides):
    data = {}
    for name, field in form.fields.items():
        key = form.add_prefix(name)
        value = overrides.get(name, form[name].value())
        if field.disabled:
            continue
        if isinstance(field, forms.FileField):
            if name in overrides:
                data[key] = SimpleUploadedFile(
                    value["filename"], base64.b64decode(value["content_base64"]), "application/pdf"
                )
        elif isinstance(field.widget, forms.CheckboxInput):
            if value:
                data[key] = "on"
        elif isinstance(field.widget, forms.MultiWidget):
            parts = value.split("T") if name in overrides else field.widget.decompress(value)
            for index, part in enumerate(parts):
                data[f"{key}_{index}"] = "" if part is None else str(part)
        elif isinstance(field, forms.MultipleChoiceField) or isinstance(field, forms.ModelMultipleChoiceField):
            if value:
                data[key] = value
        elif isinstance(field, forms.JSONField) and name in overrides:
            data[key] = json.dumps(value)
        else:
            data[key] = value if value is not None else ""
    return data


def url(model, verb, pk=None):
    opts = model._meta
    return reverse(f"admin:{opts.app_label}_{opts.model_name}_{verb}", args=[pk] if pk else [])


def submit(client, model, pk, values, *, child=None, **extra):
    target = url(model, "change" if pk else "add", pk)
    page = client.get(target)
    if page.status_code != 200 or "adminform" not in page.context_data:
        raise AssertionError(f"Could not open {target} ({page.status_code}).")
    form = page.context_data["adminform"].form
    data = field_inputs(form, values)
    if "builder_revision" in page.context_data:
        data["draft_revision"] = page.context_data["builder_revision"]
        data["draft_schema"] = page.context_data["builder_schema_text"]
    for inline in page.context_data["inline_admin_formsets"]:
        group = inline.formset
        data[f"{group.prefix}-TOTAL_FORMS"] = group.initial_form_count()
        data[f"{group.prefix}-INITIAL_FORMS"] = group.initial_form_count()
        patch = child if child and group.model._meta.label == child["model"] else {}
        for row in group.initial_forms:
            matches = patch.get("pk") == str(row.instance.pk)
            data.update(field_inputs(row, patch.get("values", {}) if matches else {}))
            if matches and patch["operation"] == "delete":
                data[row.add_prefix("DELETE")] = "on"
        if patch.get("operation") == "create":
            extra_row = group.empty_form
            extra_row.prefix = group.add_prefix(group.initial_form_count())
            data.update(field_inputs(extra_row, patch["values"]))
            data[f"{group.prefix}-TOTAL_FORMS"] += 1
    return client.post(target, {**data, **extra, "_save": "Save"})


def outcome(obj):
    """Database values except per-request timestamps, generated codes, storage paths and row identities."""
    data = {}
    for f in obj._meta.concrete_fields:
        if (
            f.primary_key
            or f.name in {"created_at", "updated_at", "ticket_code", "password", "last_login", "date_joined"}
            or getattr(f, "auto_now_add", False)
            or getattr(f, "auto_now", False)
        ):
            continue
        value = f.value_from_object(obj)
        if f.name in {
            "key_id",
            "barcode",
            "private_key_pem",
            "public_key_pem",
            "token",
            "expires_at",
            "opted_out_at",
            "contacts_unsubscribed_at",
            "rotated_at",
            "hmac_secret",
            "hmac_key_secret",
        }:
            value = bool(value)
        if hasattr(value, "storage"):
            value = bool(value)
        data[f.attname] = value
    for f in obj._meta.many_to_many:
        data[f.name] = list(getattr(obj, f.name).order_by("pk").values_list("pk", flat=True))
    return data
