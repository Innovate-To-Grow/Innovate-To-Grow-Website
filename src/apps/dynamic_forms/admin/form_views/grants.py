"""Who may do what on one form: the Access page (``manage_access`` only).

Each row is an Admin holding a grant, with one checkbox per capability; a new Admin can be added with chosen
capabilities. Only the rows the page showed are changed (a grant added meanwhile by someone else is left alone).
Changes go through ``set_grant`` / ``revoke_grant``, which audit ``grant_added`` / ``grant_changed`` /
``grant_removed``. At least one active Admin must keep ``manage_access``, so nobody locks the form's access by
accident; the check and the changes run under the form row's lock, so two people removing each other at the same
time cannot both succeed.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseNotAllowed, HttpResponseRedirect

from ...access import can_use_forms_admin, has_capability, revoke_grant, set_grant
from ...constants import CAPABILITIES, CAPABILITY_LABELS
from ...models import DynamicForm, DynamicFormGrant
from ..common import forget, form_change_url, form_tool_url, has, local_time, render_page, require

TEMPLATE = "admin/dynamic_forms/dynamicform/access.html"
LAST_MANAGER = (
    "At least one active Admin must keep “Manage access and delete the form”. Give it to someone else before "
    "removing it from the last holder."
)
NEW_WITHOUT_CAPABILITIES = "Choose at least one capability for the person you are adding."
UNKNOWN_MEMBER = "Choose an active Admin to add."


def member_label(member) -> str:
    name = " ".join(str(member.get_full_name() or "").split())
    return f"{name} ({member.email})" if name else str(member.email or member.pk)


def _posted(post, key) -> list[str]:
    values = set(post.getlist(key))
    return [capability for capability in CAPABILITIES if capability in values]


def _plan(request, grants, candidates):
    """``(changes, new_member, new_caps, errors)`` from the POST: changes map a shown grant to its new list."""
    shown = set(request.POST.getlist("members"))
    changes = {
        grant: _posted(request.POST, f"caps_{grant.member_id}") for grant in grants if str(grant.member_id) in shown
    }
    new_id = request.POST.get("new_member", "").strip()
    new_member = next((member for member in candidates if str(member.pk) == new_id), None) if new_id else None
    new_caps = _posted(request.POST, "caps_new") if new_member else []
    errors = []
    if new_id and new_member is None:
        errors.append(UNKNOWN_MEMBER)
    if new_member is not None and not new_caps:
        errors.append(NEW_WITHOUT_CAPABILITIES)
    after = [(grant.member, changes.get(grant, list(grant.capabilities or []))) for grant in grants]
    after.append((new_member, new_caps))
    if not any("manage_access" in caps and can_use_forms_admin(member) for member, caps in after):
        errors.append(LAST_MANAGER)
    return changes, new_member, new_caps, errors


def _apply(request, form, changes, new_member, new_caps) -> int:
    changed = 0
    for grant, capabilities in changes.items():
        if capabilities == [c for c in CAPABILITIES if c in (grant.capabilities or [])]:
            continue
        if capabilities:
            set_grant(form, grant.member, capabilities, granted_by=request.user)
        else:
            revoke_grant(form, grant.member, actor=request.user)
        changed += 1
    if new_member is not None:
        set_grant(form, new_member, new_caps, granted_by=request.user)
        changed += 1
    return changed


def _rows(grants) -> list[dict]:
    return [
        {
            "member_id": str(grant.member_id),
            "label": member_label(grant.member),
            "capabilities": set(grant.capabilities or []),
            "granted_by": member_label(grant.granted_by) if grant.granted_by else "—",
            "updated": local_time(grant.updated_at),
        }
        for grant in grants
    ]


def _grants(form) -> list:
    return list(DynamicFormGrant.objects.filter(form=form).select_related("member", "granted_by"))


def _save(request, form, candidates):
    """Apply the POST: ``(redirect, errors)``; the redirect is None when the page must be shown again."""
    try:
        with transaction.atomic():
            DynamicForm.objects.select_for_update().filter(pk=form.pk).first()
            if not has_capability(request.user, form, "manage_access"):  # revoked while the page was open
                raise PermissionDenied
            changes, new_member, new_caps, errors = _plan(request, _grants(form), candidates)
            if errors:
                return None, errors
            changed = _apply(request, form, changes, new_member, new_caps)
    except ValueError as exc:
        return None, [str(exc)]
    forget(request)
    messages.success(request, "Access was saved." if changed else "Nothing changed.")
    still_manager = has(request, form, "manage_access")
    return HttpResponseRedirect(form_tool_url(form.pk, "access") if still_manager else form_change_url(form.pk)), []


def access_view(model_admin, request, form):
    require(request, form, "manage_access")
    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    admins = get_user_model().objects.filter(is_staff=True, is_active=True).order_by("first_name", "email")
    held = set(DynamicFormGrant.objects.filter(form=form).values_list("member_id", flat=True))
    candidates = [member for member in admins if member.pk not in held]
    errors: list[str] = []
    if request.method == "POST":
        redirect, errors = _save(request, form, candidates)
        if redirect is not None:
            return redirect
    grants = _grants(form)
    return render_page(
        request,
        model_admin,
        TEMPLATE,
        title="Access to this form",
        obj=form,
        status=400 if errors else 200,
        errors=errors,
        rows=_rows(grants),
        capabilities=[(name, CAPABILITY_LABELS[name]) for name in CAPABILITIES],
        candidates=[(str(member.pk), member_label(member)) for member in candidates],
        cancel_url=form_change_url(form.pk),
    )
