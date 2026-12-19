"""The one error type of the public and member API, rendered as ``{"detail", "code"}`` plus optional extras.

Details are fixed English sentences: they never echo respondent input, codes, tokens or storage locations.
"""

from rest_framework import status

INVALID_ANSWERS_DETAIL = "Some answers need your attention."
ACCOUNT_CHANGED_DETAIL = "Your account information changed. Review the form and submit again."
VERIFICATION_DETAIL = "Verify the highlighted answers before submitting."


class FormApiError(Exception):
    """An expected refusal: ``code`` is the machine-readable reason, ``status`` the HTTP status."""

    def __init__(self, code: str, detail: str, *, status: int = 400, field_errors=None, extra=None):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status
        self.field_errors = {str(key): list(messages) for key, messages in (field_errors or {}).items()}
        self.extra = dict(extra or {})

    def payload(self) -> dict:
        body = {"detail": self.detail, "code": self.code, **self.extra}
        if self.field_errors:
            body["field_errors"] = self.field_errors
        return body


def not_found(detail: str = "This form is not available.") -> FormApiError:
    return FormApiError("not_found", detail, status=status.HTTP_404_NOT_FOUND)


def invalid_request(detail: str = "The request is not valid.") -> FormApiError:
    return FormApiError("invalid_request", detail)


def login_required() -> FormApiError:
    return FormApiError("login_required", "Sign in to respond to this form.", status=status.HTTP_403_FORBIDDEN)


def not_eligible(detail: str) -> FormApiError:
    return FormApiError("not_eligible", detail, status=status.HTTP_403_FORBIDDEN)


def conflict(code: str, detail: str, **kwargs) -> FormApiError:
    return FormApiError(code, detail, status=status.HTTP_409_CONFLICT, **kwargs)


def submission_conflict() -> FormApiError:
    return conflict("submission_conflict", "This submission conflicts with another one. Reload the form and try again.")


def answers_error(code: str, field_errors: dict) -> FormApiError:
    """``invalid_answers`` (400), ``account_value_changed`` or ``verification_required`` (409) with field errors."""
    if code == "invalid_answers":
        return FormApiError(code, INVALID_ANSWERS_DETAIL, field_errors=field_errors)
    detail = ACCOUNT_CHANGED_DETAIL if code == "account_value_changed" else VERIFICATION_DETAIL
    return conflict(code, detail, field_errors=field_errors)
