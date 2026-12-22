"""The checks every respondent action passes: the form exists and was published, is open, the client holds the
current version, and the respondent may answer it (Login Required / Restricted). Writers call them again under the
form's row lock (``lock_form``) so nothing changes between the check and the write."""

from apps.dynamic_forms.constants import MEMBER_ACCESS_MODES, AccessMode, FormStatus, StatusReason
from apps.dynamic_forms.services.lifecycle import effective_status
from apps.dynamic_forms.services.schema import email_domain_allowed

from .errors import conflict, invalid_request, login_required, not_eligible, not_found
from .versions import has_member_profile, version_items, version_ref

STALE_VERSION_DETAIL = "This form was updated. Review your answers and submit again."
NOT_ELIGIBLE_DEFAULT = "Your account is not eligible to respond to this form."


def find_form(slug):
    """The form behind ``slug`` once it has been published (404 for unknown or never-published forms)."""
    from apps.dynamic_forms.models import DynamicForm

    form = DynamicForm.objects.filter(slug=str(slug or "").strip().lower()).first()
    if form is None or form.published_version_id is None:
        raise not_found()
    return form


def lock_form(form):
    """Re-read ``form`` under its row lock (``select_for_update``): call inside ``transaction.atomic``."""
    from apps.dynamic_forms.models import DynamicForm

    return DynamicForm.objects.select_for_update().get(pk=form.pk)


def current_version(form):
    from apps.dynamic_forms.models import DynamicFormVersion

    return DynamicFormVersion.objects.get(pk=form.published_version_id)


def require_open(form, *, now=None):
    """Refuse unless the form takes responses now: 409 ``form_not_open`` / ``form_full`` / ``form_closed`` (archived
    forms answer ``form_closed`` too)."""
    availability = effective_status(form, now=now)
    if availability.is_open:
        return availability
    if availability.status == FormStatus.SCHEDULED:
        raise conflict("form_not_open", "This form is not open yet.")
    if availability.reason == StatusReason.CAPACITY:
        raise conflict("form_full", "This form has reached its response limit.")
    if availability.status == FormStatus.DRAFT:
        raise not_found()
    raise conflict("form_closed", "This form is closed.")


def require_version(form, version_id):
    """The current published version when ``version_id`` names it; 409 ``stale_version`` (with it) otherwise."""
    version = current_version(form)
    if str(version.pk) != str(version_id):
        raise conflict("stale_version", STALE_VERSION_DETAIL, extra={"version": version_ref(version)})
    return version


def require_supported(form, version) -> None:
    """Account-linked questions need a signed-in respondent: a public form carrying them (only reachable through
    raw database writes, since the lifecycle refuses it) is refused instead of answered without an account."""
    if form.access_mode not in MEMBER_ACCESS_MODES and has_member_profile(version_items(version)):
        raise invalid_request("This form cannot be answered right now.")


def restricted_detail(domains) -> str:
    names = [f"@{domain}" for domain in domains]
    if not names:
        return NOT_ELIGIBLE_DEFAULT
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
    return f"Only members with a verified email address ending in {listed} can respond to this form."


def eligibility(form, member) -> tuple[bool, str, str]:
    """``(eligible, code, detail)``: Restricted forms need a VERIFIED account email in an allowed domain (or one of
    its subdomains). Other access modes are always eligible here (sign-in is checked by ``require_access``)."""
    from apps.authn.models import ContactEmail

    if form.access_mode != AccessMode.RESTRICTED:
        return True, "", ""
    domains = [domain for domain in form.allowed_email_domains or [] if isinstance(domain, str) and domain]
    if member is not None and domains:
        addresses = ContactEmail.objects.filter(member=member, verified=True).values_list("email_address", flat=True)
        if any(email_domain_allowed(address.strip().lower(), domains) for address in addresses):
            return True, "", ""
    return False, "not_eligible", restricted_detail(domains)


def require_access(form, principal) -> None:
    """403 ``login_required`` for guests of member-only forms, 403 ``not_eligible`` for ineligible members."""
    if form.access_mode in MEMBER_ACCESS_MODES and principal.member is None:
        raise login_required()
    eligible, _code, detail = eligibility(form, principal.member)
    if not eligible:
        raise not_eligible(detail)
