"""Shared form-validation rule of the configs of which only one row may be active."""


class SingleActiveConfigMixin:
    """Let a ModelForm activate a second row: ``save()`` swaps the active row atomically.

    Django 5.2 validates the conditional ``UniqueConstraint(is_active, condition=is_active)`` against the row that is
    still active, so without this the admin form refused the very switch the field help text promises. The partial
    unique index still guards the database.
    """

    def validate_constraints(self, exclude=None):
        exclude = set(exclude or ())
        if self.is_active:
            exclude.add("is_active")
        super().validate_constraints(exclude=exclude)
