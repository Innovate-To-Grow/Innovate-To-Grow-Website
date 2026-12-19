"""The signed-in member's private view of a form (``GET dynamic-forms/<slug>/me/``, DESIGN 5.2).

Only what this form needs is read: profile values for the account-linked questions it has, the member's email
addresses / phone numbers only when it has an account-linked email / phone question, and the trusted channels for
an inline account update only when it has account-linked questions at all. Responses to public forms are not linked
to the member, so for them there is no existing response or draft.
"""

from apps.dynamic_forms.constants import MEMBER_ACCESS_MODES, ResponseStatus
from apps.dynamic_forms.services.schema import PROFILE_MEMBER_ATTRS, format_us_phone, us_phone_e164
from apps.dynamic_forms.services.submissions.common.gate import current_version, eligibility, find_form
from apps.dynamic_forms.services.submissions.common.results import can_edit
from apps.dynamic_forms.services.submissions.common.versions import (
    is_member_profile,
    iso,
    questions_by_id,
    version_items,
    version_settings,
)

from .drafts import draft_values, find_draft

NAME_FIELDS = ("first_name", "middle_name", "last_name")


def _profile_fields(questions) -> list[str]:
    fields = []
    for item in questions:
        account = item.get("account") if isinstance(item.get("account"), dict) else {}
        field = account.get("profile_field")
        for name in NAME_FIELDS if field == "full_name" else (field,):
            if name in PROFILE_MEMBER_ATTRS and name not in fields:
                fields.append(name)
    return fields


def _text(member, attr: str) -> str:
    value = getattr(member, attr, "")
    return value.strip() if isinstance(value, str) else ""


def _emails(member) -> list[dict]:
    from apps.authn.models import ContactEmail

    rows = sorted(
        ContactEmail.objects.filter(member=member),
        key=lambda row: (row.email_type != "primary", row.created_at),
    )
    return [
        {
            "id": str(row.pk),
            "address": row.email_address,
            "type": row.email_type,
            "is_primary": row.email_type == "primary",
            "verified": row.verified,
        }
        for row in rows
    ]


def _phones(member) -> list[dict]:
    """Verified numbers first, then oldest first; the first one is the default (phones have no primary flag)."""
    from apps.authn.models import ContactPhone

    rows = sorted(ContactPhone.objects.filter(member=member), key=lambda row: (not row.verified, row.created_at))
    return [
        {
            "id": str(row.pk),
            "e164": us_phone_e164(row.phone_number),
            "display": format_us_phone(row.phone_number),
            "verified": row.verified,
            "is_default": index == 0,
        }
        for index, row in enumerate(rows)
    ]


def _trusted_channels(member) -> list[dict]:
    from apps.authn.services.account import trusted_step_up_targets

    return [
        {"kind": target.kind, "contact_id": target.contact_id, "masked": target.masked}
        for target in trusted_step_up_targets(member)
    ]


def _existing_response(form, member, settings: dict) -> dict | None:
    from apps.dynamic_forms.models import DynamicFormResponse

    response = (
        DynamicFormResponse.objects.filter(form=form, member=member, status=ResponseStatus.SUBMITTED)
        .order_by("-submitted_at", "-created_at")
        .first()
    )
    if response is None:
        return None
    return {
        "id": str(response.pk),
        "number": response.number,
        "submitted_at": iso(response.submitted_at),
        "editable_until": iso(response.edit_until),
        "can_edit": can_edit(form, response, settings),
    }


def _draft(form, member, settings: dict) -> dict | None:
    if settings.get("allow_save_resume") is not True:
        return None
    draft = find_draft(form, member)
    return {"answers": draft_values(draft), "updated_at": iso(draft.updated_at)} if draft is not None else None


def member_context(request, slug) -> dict:
    form = find_form(slug)
    member = request.user
    version = current_version(form)
    settings = version_settings(version)
    linked = [item for item in questions_by_id(version_items(version)).values() if is_member_profile(item)]
    eligible, code, detail = eligibility(form, member)
    members_only = form.access_mode in MEMBER_ACCESS_MODES
    body = {
        "eligibility": {"eligible": eligible, "code": code, "detail": detail},
        "existing_response": _existing_response(form, member, settings) if members_only else None,
        "draft": _draft(form, member, settings) if members_only else None,
        "profile": {field: _text(member, PROFILE_MEMBER_ATTRS[field]) for field in _profile_fields(linked)},
        "trusted_channels": _trusted_channels(member) if linked else [],
    }
    types = {item.get("type") for item in linked}
    if "email" in types:
        body["emails"] = _emails(member)
    if "phone" in types:
        body["phones"] = _phones(member)
    return body
