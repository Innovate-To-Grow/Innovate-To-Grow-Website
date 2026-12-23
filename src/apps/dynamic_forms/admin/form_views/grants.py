"""Who may do what on one form: the Access page (``manage_access`` only).

Each row is an Admin holding a grant, with one checkbox per capability; a new Admin can be added with chosen
capabilities. Only the rows the page showed are changed (a grant added meanwhile by someone else is left alone).
Changes go through ``set_grant`` / ``revoke_grant``, which audit ``grant_added`` / ``grant_changed`` /
``grant_removed``. At least one active Admin must keep ``manage_access``, so nobody locks the form's access by
accident; the check and the changes run under the form row's lock, so two people removing each other at the same
time cannot both succeed.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseNotAllowed, HttpResponseRedirect

from ...access import has_capability
from ...constants import CAPABILITIES, CAPABILITY_LABELS
from ...models import DynamicForm
from ..common import forget, form_change_url, form_tool_url, has, local_time, render_page, require
from . import access_plan

TEMPLATE = "admin/dynamic_forms/dynamicform/access.html"


def member_label(member) -> str:
    name = " ".join(str(member.get_full_name() or "").split())
    return f"{name} ({member.email})" if name else str(member.email or member.pk)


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


def _save(request, form, candidates):
    """Apply the POST: ``(redirect, errors)``; the redirect is None when the page must be shown again."""
    try:
        with transaction.atomic():
            DynamicForm.objects.select_for_update().filter(pk=form.pk).first()
            if not has_capability(request.user, form, "manage_access"):  # revoked while the page was open
                raise PermissionDenied
            replacements = {pk: request.POST.getlist(f"caps_{pk}") for pk in request.POST.getlist("members")}
            changes, new_member, new_caps, errors = access_plan.plan_grants(
                access_plan.current_grants(form),
                candidates,
                replacements,
                new_id=request.POST.get("new_member", "").strip(),
                capabilities=request.POST.getlist("caps_new"),
            )
            if errors:
                return None, errors
            changed = access_plan.apply_grants(request.user, form, changes, new_member, new_caps)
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
    candidates = access_plan.candidates(form)
    errors: list[str] = []
    if request.method == "POST":
        redirect, errors = _save(request, form, candidates)
        if redirect is not None:
            return redirect
    grants = access_plan.current_grants(form)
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
