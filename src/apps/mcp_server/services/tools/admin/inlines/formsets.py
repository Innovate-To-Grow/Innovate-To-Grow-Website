"""The inline rows a call writes, as the admin's own formsets: bound to the call's POST the way
``ModelAdmin._create_formsets`` binds them, validated, then saved by the admin's ``save_related`` with the parent
(``writes.save``) and reported back."""

from dataclasses import dataclass, field

from django.contrib import messages
from django.forms.formsets import DELETION_FIELD_NAME

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import ToolError
from ..bridge.form_data import form_errors
from .rows import admin_formsets

UNCHANGED_ROW = "Nothing in it differs from an empty row, so I2G Admin would not add it: give a value that does."


@dataclass
class InlineWrite:
    """One named inline: its admin, its POST prefix and what the call does to its rows (pks as strings)."""

    inline: object
    prefix: str
    shown: dict = field(default_factory=dict)  # pk → the row as the page showed it before the write
    before: dict = field(default_factory=dict)  # pk → {field name: stored value}, for the approval gates
    changes: list = field(default_factory=list)
    deletes: list = field(default_factory=list)
    adds: int = 0
    formset: object = None

    @property
    def label(self) -> str:
        return self.inline.model._meta.label


@dataclass(frozen=True)
class RowChange:
    """A row the validated formsets add, change or delete. ``before``: its stored values (none for a new row)."""

    model: type
    kind: str
    instance: object
    before: dict | None = None
    pk: str | None = None


@dataclass
class InlinePlan:
    writes: list = field(default_factory=list)
    data: dict = field(default_factory=dict)

    def bind(self, model_admin, request, instance, change: bool) -> list:
        """The named inlines' formsets on the call's POST (``instance``: the parent form's instance)."""
        planned = {write.prefix: write for write in self.writes}
        formsets = []
        for formset_class, inline, prefix in admin_formsets(model_admin, request, instance if change else None):
            write = planned.get(prefix)
            if write is None or write.inline.model is not inline.model:
                continue
            formset = formset_class(**model_admin.get_formset_kwargs(request, instance, inline, prefix))
            if not inline.has_change_permission(request, instance if change else None):
                _skip_view_only_rows(request, instance, formset, inline)
            write.formset = formset
            formsets.append(formset)
        if len(formsets) != len(self.writes):
            raise ToolError("The record's inline tables changed while saving; nothing was saved. Try again.")
        return formsets

    def errors(self) -> dict:
        """``{label: {"rows": [...], "errors": [...]}}`` for each inline the admin refused (empty when all valid)."""
        refused = {}
        for write in self.writes:
            formset = write.formset
            valid = formset.is_valid()
            rows = [
                {"row": _row_name(write, index, form), "errors": form_errors(form)}
                for index, form in enumerate(formset.forms)
                if form.errors
            ]
            rows += [
                {"row": _row_name(write, index, form), "errors": {"non_field_errors": [UNCHANGED_ROW]}}
                for index, form in enumerate(formset.forms)
                if index >= formset.initial_form_count() and not form.errors and not form.has_changed()
            ]
            non_form = [str(error) for error in formset.non_form_errors()]
            if not valid or rows or non_form:
                refused[write.label] = {"rows": rows, **({"errors": non_form} if non_form else {})}
        return refused

    def changes(self) -> list[RowChange]:
        """Every row the validated formsets add, change or delete."""
        found = []
        for write in self.writes:
            model, formset = write.inline.model, write.formset
            for form in formset.initial_forms:
                pk = str(form.instance.pk)
                if pk in write.deletes:
                    found.append(RowChange(model, "delete", write.shown[pk], write.before[pk], pk))
                elif form.has_changed():
                    found.append(RowChange(model, "change", form.instance, write.before.get(pk), pk))
            found += [RowChange(model, "add", form.instance) for form in formset.extra_forms if form.has_changed()]
        return found

    def report(self, request) -> list:
        """After the save: one admin message per inline naming the rows added (with their new pks), changed and
        deleted, and those rows (a deleted one as the page showed it)."""
        touched = []
        for write in self.writes:
            if not write.changes and not write.deletes and not write.adds:
                continue
            formset = write.formset
            added = list(formset.new_objects)
            changed = [obj for obj, _names in formset.changed_objects]
            deleted = [write.shown[pk] for pk in write.deletes]
            touched += added + changed + deleted
            parts = [
                f"{verb} {', '.join(f'{record_repr(row)} (pk {pk})' for row, pk in rows)}"
                for verb, rows in (
                    ("added", [(row, row.pk) for row in added]),
                    ("changed", [(row, row.pk) for row in changed]),
                    ("deleted", [(write.shown[pk], pk) for pk in write.deletes]),
                )
                if rows
            ]
            messages.success(request, f"{write.label} rows: {'; '.join(parts) or 'nothing changed'}.")
        return touched


def _row_name(write, index: int, form) -> str:
    if index < write.formset.initial_form_count():
        return f"pk {form.instance.pk}"
    return f"new row {index - write.formset.initial_form_count() + 1}"


def _skip_view_only_rows(request, obj, formset, inline) -> None:
    """Rows the owner may only view are not validated unless deleted, as ``ModelAdmin._create_formsets`` does."""
    for index, form in enumerate(formset.initial_forms):
        if inline.has_delete_permission(request, obj) and f"{formset.prefix}-{index}-{DELETION_FIELD_NAME}" in (
            request.POST
        ):
            continue
        form._errors = {}
        form.cleaned_data = form.initial
