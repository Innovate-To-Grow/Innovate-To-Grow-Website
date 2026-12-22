"""Validating a submission's answers against EVERY question of the version (DESIGN 5.3).

Answers are keyed by question id. A key that is not a question of the version (a layout item, a retired or forged
id) is refused, every question is checked whether or not it was answered (requiredness), and each kind of question
has its own rules: account-linked values come from the account, typed-in contacts may need a proof, file answers
must name usable uploads. All problems are reported together, keyed by question id: ``invalid_answers`` (400) wins
over ``account_value_changed`` (409), which wins over ``verification_required`` (409).
"""

from apps.dynamic_forms.services.submissions.common.errors import answers_error, invalid_request
from apps.dynamic_forms.services.submissions.common.versions import is_member_profile, questions_by_id

from .contacts import contact_answer
from .context import (
    CHANGED,
    INVALID,
    PROBLEM_CODES,
    UNVERIFIED,
    AnswerOutcome,
    AnswerPlan,
    FieldProblem,
    normalized,
    required_message,
)
from .files import file_answer, total_problem
from .profile import account_answer

UNKNOWN_MESSAGE = "This question is not part of the form. Reload the form and try again."
ALL_KEY = "__all__"
MAX_KEY_LENGTH = 40
# Unknown keys reported one by one; any further ones share ``__all__`` (a body of thousands of junk keys must not
# come back as an equally large error).
MAX_REPORTED_UNKNOWN = 20
CONTACT_TYPES = frozenset({"email", "phone"})


def _answer(ctx, item: dict, raw) -> AnswerOutcome:
    if is_member_profile(item):
        return account_answer(ctx, item, raw)
    if item["type"] in CONTACT_TYPES:
        return contact_answer(ctx, item, raw)
    if item["type"] == "file_upload":
        return file_answer(ctx, item, raw)
    return AnswerOutcome(value=normalized(item, raw))


def _unknown_key(key, index: int) -> str:
    """The field-error key of the ``index``-th answer to no question: the key itself when it is short text and among
    the first ``MAX_REPORTED_UNKNOWN``, else ``__all__``."""
    if index < MAX_REPORTED_UNKNOWN and isinstance(key, str) and 0 < len(key) <= MAX_KEY_LENGTH:
        return key
    return ALL_KEY


def _error(problems: dict):
    kinds = {problem.kind for problem in problems.values()}
    code = next(PROBLEM_CODES[kind] for kind in (INVALID, CHANGED, UNVERIFIED) if kind in kinds)
    field_errors: dict[str, list[str]] = {}
    for key, problem in problems.items():
        field_errors.setdefault(key, []).append(problem.message)
    return answers_error(code, field_errors)


def validate_answers(ctx, answers) -> AnswerPlan:
    """The plan of a valid submission (values, snapshot extras, proofs to consume, uploads to attach).

    Raises ``FormApiError`` (``invalid_request``, ``invalid_answers``, ``account_value_changed`` or
    ``verification_required``) otherwise. Nothing is written here."""
    if not isinstance(answers, dict):
        raise invalid_request("Answers must be an object keyed by question id.")
    questions = questions_by_id(ctx.items)
    problems: dict[str, FieldProblem] = {}
    for index, key in enumerate(key for key in answers if key not in questions):
        problems[_unknown_key(key, index)] = FieldProblem(INVALID, UNKNOWN_MESSAGE)
    plan = AnswerPlan()
    for item_id, item in questions.items():
        try:
            outcome = _answer(ctx, item, answers.get(item_id))
            if outcome.value is None and item.get("required") is True:
                raise FieldProblem(INVALID, required_message(item))
        except FieldProblem as problem:
            problems[item_id] = problem
            continue
        plan.add(item_id, outcome)
    if not problems:
        message = total_problem(plan, ctx.settings)
        if message:
            problems[plan.uploads[0].field_id] = FieldProblem(INVALID, message)
    if problems:
        raise _error(problems)
    return plan
