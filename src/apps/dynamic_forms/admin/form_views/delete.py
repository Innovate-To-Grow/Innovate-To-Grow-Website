"""Delete a form: only with ``manage_access``, only while it has no submitted responses, no uploaded files and no
CMS block placing it, and only after an explicit confirmation. Otherwise the page explains why and offers Archive.

The audit event is written before the row goes (it keeps ``form_ref``). Members' private drafts and the form's
exports, versions and grants go with it; the app's file cleanup removes the export files after the commit. The
blockers are checked again under the form row's lock (submissions take the same lock), so a response or file that
arrived after the confirmation page was opened stops the deletion instead of breaking it.
"""

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.urls import reverse

from ...constants import AuditAction, LifecycleState, ResponseStatus
from ...models import DynamicForm, DynamicFormResponse, DynamicFormUpload
from ...services.cms_link.placements import referencing_pages
from ...services.lifecycle import record
from ..common import confirm_page, form_tool_url, has, require


def blockers(form) -> list[str]:
    """Why ``form`` cannot be deleted (empty: it can)."""
    reasons = []
    submitted = DynamicFormResponse.objects.filter(form=form, status=ResponseStatus.SUBMITTED).count()
    if submitted:
        reasons.append(f"It has {submitted} submitted response{'s' if submitted != 1 else ''}.")
    uploads = DynamicFormUpload.objects.filter(form=form).count()
    if uploads:
        reasons.append(f"It has {uploads} uploaded file{'s' if uploads != 1 else ''}.")
    pages = referencing_pages(form)
    if pages:
        names = ", ".join(f"{page['title']} ({page['route']})" for page in pages[:5])
        reasons.append(f"CMS pages place it: {names}. Remove those blocks first.")
    return reasons


def _delete(form, actor) -> list[str]:
    """Delete ``form`` unless something blocks it now (under the row lock); the blockers found, if any."""
    with transaction.atomic():
        locked = DynamicForm.objects.select_for_update().filter(pk=form.pk).first()
        if locked is None:
            return []
        reasons = blockers(locked)
        if reasons:
            return reasons
        record(AuditAction.FORM_DELETED, actor=actor, form=locked, details={"slug": locked.slug})
        DynamicFormResponse.objects.filter(form=locked, status=ResponseStatus.DRAFT).delete()
        locked.delete()
    return []


def delete_view(model_admin, request, form):
    require(request, form, "manage_access")
    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    reasons = blockers(form)
    if request.method == "POST" and not reasons:
        title = str(form)
        reasons = _delete(form, request.user)
        if not reasons:
            messages.success(request, f"“{title}” was deleted.")
            return HttpResponseRedirect(reverse("admin:dynamic_forms_dynamicform_changelist"))
    alternatives = []
    if reasons and form.lifecycle_state != LifecycleState.ARCHIVED and has(request, form, "publish"):
        alternatives.append({"url": form_tool_url(form.pk, "archive"), "title": "Archive instead"})
    if reasons:
        paragraphs = ["This form cannot be deleted:", *reasons, "Archive it instead to keep its responses and files."]
    else:
        paragraphs = [
            "The form, its versions, its access grants, its exports and any private drafts are deleted. This cannot "
            "be undone.",
        ]
    return confirm_page(
        request,
        model_admin,
        form,
        title="Delete this form",
        button="" if reasons else "Delete permanently",
        danger=True,
        paragraphs=paragraphs,
        alternatives=alternatives,
        status=409 if reasons and request.method == "POST" else 200,
    )
