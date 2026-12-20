"""Exceptions raised by the dynamic form schema, settings and answer validators.

Messages are short English sentences meant for administrators (schema/settings) or respondents
(answers). They never contain respondent data.
"""

ALL_KEY = "__all__"


class SchemaError(ValueError):
    """An invalid form schema or settings document.

    ``errors`` maps an item id (questions), a setting name (settings) or ``"__all__"`` to a list of messages.
    """

    def __init__(self, errors: dict[str, list[str]]):
        self.errors = {str(key): list(messages) for key, messages in errors.items()}
        super().__init__("The form definition is not valid.")


class AnswerError(ValueError):
    """An answer that does not satisfy its question; ``messages`` is a list of respondent-facing sentences."""

    def __init__(self, messages: list[str] | str):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__(" ".join(self.messages))


class InvalidValue(ValueError):
    """Internal: one value failed a check. Validators convert it into SchemaError/AnswerError entries."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class ErrorBag:
    """Collects messages per key and raises one SchemaError at the end."""

    def __init__(self):
        self.errors: dict[str, list[str]] = {}

    def add(self, key: str, message: str) -> None:
        bucket = self.errors.setdefault(key, [])
        if message not in bucket:
            bucket.append(message)

    def extend(self, key: str, messages: list[str]) -> None:
        for message in messages:
            self.add(key, message)

    def __bool__(self) -> bool:
        return bool(self.errors)

    def raise_if_any(self) -> None:
        if self.errors:
            raise SchemaError(self.errors)
