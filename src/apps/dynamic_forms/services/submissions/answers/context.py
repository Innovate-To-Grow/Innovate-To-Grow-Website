"""The state answer validation works on, its per-question outcome and the problems it reports."""

from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property

from django.utils import timezone

from apps.dynamic_forms.services.answers import entries_by_id
from apps.dynamic_forms.services.schema import REQUIRED_MESSAGE, AnswerError, normalize_answer

INVALID = "invalid"
CHANGED = "changed"
UNVERIFIED = "unverified"
PROBLEM_CODES = {INVALID: "invalid_answers", CHANGED: "account_value_changed", UNVERIFIED: "verification_required"}


class FieldProblem(Exception):
    """One question's answer is refused: ``kind`` is INVALID (400), CHANGED or UNVERIFIED (409)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass
class AnswerContext:
    form: object
    version: object
    items: list
    settings: dict
    principal: object
    editing: object | None = None
    now: datetime = field(default_factory=timezone.now)

    @property
    def member(self):
        return self.principal.member

    @cached_property
    def previous_entries(self) -> dict:
        """The edited response's stored entries by question id (empty when not editing)."""
        return entries_by_id(self.editing.answers) if self.editing is not None else {}


@dataclass
class AnswerOutcome:
    value: object = None
    extras: dict = field(default_factory=dict)
    claim: object | None = None
    uploads: list = field(default_factory=list)


@dataclass
class AnswerPlan:
    values: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)
    claims: list = field(default_factory=list)
    uploads: list = field(default_factory=list)

    def add(self, item_id: str, outcome: AnswerOutcome) -> None:
        self.values[item_id] = outcome.value
        if outcome.extras:
            self.extras[item_id] = outcome.extras
        if outcome.claim is not None:
            self.claims.append(outcome.claim)
        self.uploads.extend(outcome.uploads)


def normalized(item: dict, raw):
    """B's type validation of a typed-in answer: the canonical value, ``None`` when empty, FieldProblem if invalid."""
    try:
        answer = normalize_answer(item, raw)
    except AnswerError as exc:
        raise FieldProblem(INVALID, exc.messages[0]) from None
    return None if answer is None else answer.value


def required_message(item: dict) -> str:
    custom = item.get("error_message")
    return custom if isinstance(custom, str) and custom.strip() else REQUIRED_MESSAGE
