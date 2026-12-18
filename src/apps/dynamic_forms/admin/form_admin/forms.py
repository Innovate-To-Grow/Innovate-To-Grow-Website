"""The small "Add dynamic form" form, and what the add and change forms share."""

from django import forms
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from unfold.widgets import UnfoldAdminTextInputWidget

from ...models import DynamicForm
from ...services.lifecycle.rules import normalize_domains

DOMAINS_HELP = (
    "Restricted forms only: respondents need a verified email address at one of these domains "
    "(for example ucmerced.edu), separated by commas."
)


class DomainsField(forms.CharField):
    """Allowed email domains typed as ``a.edu, b.edu``; cleans to the lower-cased list the model stores."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("label", "Allowed email domains")
        kwargs.setdefault("help_text", DOMAINS_HELP)
        kwargs.setdefault("widget", UnfoldAdminTextInputWidget)
        super().__init__(**kwargs)

    def prepare_value(self, value):
        if isinstance(value, list | tuple):
            return ", ".join(str(entry) for entry in value)
        return value

    def to_python(self, value):
        domains, errors = normalize_domains(super().to_python(value) or "")
        if errors:
            raise ValidationError(errors)
        return domains

    def has_changed(self, initial, data):
        try:
            return self.to_python(data) != list(initial or [])
        except ValidationError:
            return True


class ModelErrorsMixin:
    """Show a model ``clean()`` error about a field the form does not edit (read-only for this user) as a form-wide
    error instead of crashing (Django raises ``ValueError`` for an error on an unknown field). A field the form already
    refused keeps the form's own message (the model would repeat the same problem in other words)."""

    def _update_errors(self, errors):
        if hasattr(errors, "error_dict"):
            remapped: dict = {}
            for field, messages in errors.error_dict.items():
                if field != NON_FIELD_ERRORS and field in self.fields and field in self._errors:
                    continue
                key = field if field == NON_FIELD_ERRORS or field in self.fields else NON_FIELD_ERRORS
                remapped.setdefault(key, []).extend(messages)
            errors = ValidationError(remapped)
        super()._update_errors(errors)


class DynamicFormAddForm(ModelErrorsMixin, forms.ModelForm):
    """Title, slug, description and access: everything else is edited in the builder after creation."""

    allowed_email_domains = DomainsField()

    class Meta:
        model = DynamicForm
        fields = ("title", "slug", "description", "access_mode", "allowed_email_domains")
        help_texts = {
            "slug": "Lower-case letters, numbers and hyphens. CMS pages refer to the form by this name; it cannot "
            "change after the form is published or placed on a page.",
        }
