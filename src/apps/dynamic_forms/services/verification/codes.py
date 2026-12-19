"""Sending and checking a form verification code (``POST .../verification/send/`` and ``.../verify/``).

Every business check runs BEFORE ``guarded_send``, so a refused request never spends the ALTCHA proof, the
destination cooldown or the SMS budget. The destination is normalized with authn's
``normalize_dynamic_form_destination`` in both steps (the challenge endpoint uses it too) and must also pass the
question's own answer rules (e.g. allowed email domains), so a code is never sent for a value the submission refuses.
"""

import logging
from dataclasses import dataclass

from rest_framework import status
from rest_framework.exceptions import ValidationError

from apps.dynamic_forms.services.schema import AnswerError, normalize_answer
from apps.dynamic_forms.services.submissions.answers.contacts import account_has_verified
from apps.dynamic_forms.services.submissions.common.errors import FormApiError, invalid_request
from apps.dynamic_forms.services.submissions.common.gate import (
    find_form,
    require_access,
    require_open,
    require_version,
)
from apps.dynamic_forms.services.submissions.common.principal import Principal, principal_for_request
from apps.dynamic_forms.services.submissions.common.versions import is_member_profile

from .context import PURPOSE, context_identifier, verifiable_item

logger = logging.getLogger(__name__)

SENT_DETAIL = "Verification code sent."
UNAVAILABLE_DETAIL = "Verification service is unavailable. Please try again later."


@dataclass(frozen=True)
class CodeTarget:
    form: object
    version: object
    item: dict
    principal: Principal
    destination: str
    context: str

    @property
    def kind(self) -> str:
        return self.item["type"]


def _destination(item: dict, raw, member) -> str:
    from apps.authn.services.send_verification import normalize_dynamic_form_destination

    item_id = item["id"]
    try:
        destination = normalize_dynamic_form_destination(item["type"], raw)
        answer = normalize_answer(item, raw)
    except ValidationError as exc:
        message = str((exc.detail.get("destination") or ["Enter a valid destination."])[0])
        raise FormApiError("invalid_destination", message, field_errors={item_id: [message]}) from None
    except AnswerError as exc:
        raise FormApiError("invalid_destination", exc.messages[0], field_errors={item_id: exc.messages}) from None
    if is_member_profile(item) and (answer is None or not account_has_verified(member, item["type"], answer.value)):
        message = "Choose a verified contact from your account."
        raise FormApiError("invalid_destination", message, field_errors={item_id: [message]})
    return destination


def resolve_target(request, slug, data: dict) -> CodeTarget:
    """The open form, current version and verifiable question of a send/verify request, and its destination."""
    form = find_form(slug)
    require_open(form)
    version = require_version(form, data["version_id"])
    item = verifiable_item(version, data["field_id"])
    if item is None:
        raise invalid_request("This question does not take a verification code.")
    principal = principal_for_request(request)
    require_access(form, principal)
    destination = _destination(item, data["destination"], principal.member)
    context = context_identifier(form, version, item["id"], principal)
    return CodeTarget(form, version, item, principal, destination, context)


def _perform_send(target: CodeTarget):
    if target.kind == "email":
        from apps.authn.services.email.challenges import issue_email_challenge

        challenge = issue_email_challenge(
            member=target.principal.member,
            purpose=PURPOSE,
            target_email=target.destination,
            context_identifier=target.context,
        )
        return {"detail": SENT_DETAIL, "challenge_id": str(challenge.pk)}, status.HTTP_200_OK
    from apps.authn.services.sms import start_phone_verification

    result = start_phone_verification(
        target.destination, purpose=PURPOSE, member=target.principal.member, context_identifier=target.context
    )
    return {"detail": SENT_DETAIL, "challenge_id": str(result["challenge_id"])}, status.HTTP_200_OK


def send_code(request, target: CodeTarget):
    """Send the code through the send-verification guard; the guard's ``Response`` (replayed on retries)."""
    from apps.authn.services.send_verification import (
        OP_DYNAMIC_FORM_SEND_EMAIL_CODE,
        OP_DYNAMIC_FORM_SEND_PHONE_CODE,
        fingerprint_payload,
        guarded_send,
    )
    from apps.authn.services.send_verification.rules.constants import (
        EMAIL_CHANNEL,
        KIND_EMAIL,
        KIND_PHONE,
        SMS_CHANNEL,
    )

    is_email = target.kind == "email"
    fingerprint = {"field": target.item["id"], "destination": target.destination, "context": target.context}
    return guarded_send(
        request,
        operation=OP_DYNAMIC_FORM_SEND_EMAIL_CODE if is_email else OP_DYNAMIC_FORM_SEND_PHONE_CODE,
        destination_kind=KIND_EMAIL if is_email else KIND_PHONE,
        destination_normalized=target.destination,
        fingerprint=fingerprint_payload(fingerprint),
        channel=EMAIL_CHANNEL if is_email else SMS_CHANNEL,
        perform=lambda: _perform_send(target),
    )


def _invalid_code() -> FormApiError:
    from apps.authn.constants import VERIFICATION_INVALID

    return FormApiError("verification_invalid", VERIFICATION_INVALID)


def _throttled() -> FormApiError:
    from apps.authn.constants import VERIFICATION_THROTTLED

    return FormApiError("verification_throttled", VERIFICATION_THROTTLED, status=status.HTTP_429_TOO_MANY_REQUESTS)


def _check(target: CodeTarget, *, code: str, challenge_id: str) -> dict:
    member = target.principal.member
    if target.kind == "email":
        from apps.authn.services.email.challenges import verify_email_code_and_mint_token

        challenge, token = verify_email_code_and_mint_token(
            purpose=PURPOSE,
            target_email=target.destination,
            code=code,
            member=member,
            challenge_id=challenge_id,
            context_identifier=target.context,
        )
        return {"verified": True, "challenge_id": str(challenge.pk), "verification_token": token}
    from apps.authn.services.sms import check_phone_verification

    challenge = check_phone_verification(
        target.destination,
        code,
        challenge_id=challenge_id,
        purpose=PURPOSE,
        member=member,
        context_identifier=target.context,
        consume=False,
    )
    return {"verified": True, "challenge_id": str(challenge.pk)}


def verify_code(target: CodeTarget, *, code: str, challenge_id: str) -> dict:
    """``{"verified": true, "challenge_id"[, "verification_token"]}``; the proof is consumed later, at submit."""
    from apps.authn.services.email.challenges import AuthChallengeInvalid, AuthChallengeThrottled
    from apps.authn.services.sms import PhoneVerificationInvalid, PhoneVerificationThrottled

    try:
        return _check(target, code=code, challenge_id=challenge_id)
    except (AuthChallengeInvalid, PhoneVerificationInvalid):
        raise _invalid_code() from None
    except (AuthChallengeThrottled, PhoneVerificationThrottled):
        raise _throttled() from None
    except Exception as exc:  # noqa: BLE001 - a provider/database fault answers 503; only its type is logged.
        logger.warning("Dynamic form code check failed (%s)", type(exc).__name__)
        raise FormApiError("verification_unavailable", UNAVAILABLE_DETAIL, status=503) from None
