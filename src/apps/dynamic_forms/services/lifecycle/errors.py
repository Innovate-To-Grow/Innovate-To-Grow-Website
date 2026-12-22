"""Errors raised by the form lifecycle services. Messages are admin-facing English and carry no respondent data."""


class LifecycleError(Exception):
    """A lifecycle action that is not allowed in the form's current state.

    ``code`` is a stable machine-readable reason; ``errors`` optionally maps a field, setting or item id (or
    ``"__all__"``) to messages, in the same shape as the schema validators' ``SchemaError.errors``.
    """

    def __init__(self, message: str, *, code: str = "invalid", errors: dict[str, list[str]] | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.errors = {key: list(messages) for key, messages in (errors or {}).items()}


class StaleDraftError(LifecycleError):
    """The draft changed since the editor loaded it (``expected_revision`` no longer matches)."""

    def __init__(self, current_revision: int):
        super().__init__(
            "Someone else saved this form after you opened it. Reload the page to see their changes, then edit again.",
            code="stale_draft",
        )
        self.current_revision = current_revision


class FormImportError(LifecycleError):
    """A portable form file that cannot be imported."""
