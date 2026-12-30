"""Public model changes that have no separate Publish button in the Admin."""

from ...core import PermissionDeniedError

LIVE = {"cms.eventarchive", "cms.headerlink", "cms.menu", "cms.footercontent", "event.currentprojectschedule"}
ALWAYS_VISIBLE = {"cms.apppagecontent", "cms.newsarticle", "cms.sitesettings", "cms.cmsembedwidget"}


def affects_public(model, before, instance):
    label = model._meta.label_lower
    if label in LIVE:
        return instance.is_active
    if label == "projects.project":
        return instance.semester.is_published or before["previously_public"]
    if label == "event.currentproject":
        return instance.schedule.is_active or before["previously_public"]
    if label == "projects.semester":
        return instance.is_published
    if label == "cms.sponsor":
        return not instance.is_hidden
    if label == "event.event":
        return instance.registration_open
    return label in ALWAYS_VISIBLE


def prior_publication(model, obj):
    if model._meta.label_lower == "projects.project":
        return {"previously_public": bool(obj and obj.semester.is_published)}
    if model._meta.label_lower == "event.currentproject":
        return {"previously_public": bool(obj and obj.schedule.is_active)}
    return {}


def publishing_changes(ctx, form, before, created):
    model = type(form.instance)
    label = model._meta.label_lower
    hits = []
    if (created or form.has_changed()) and affects_public(model, before, form.instance):
        hits.append({"reason": "Publishes or edits content on the public site", "fields": form.changed_data})
    if label == "event.currentprojectschedule" and (
        "auto_sync_enabled" in form.changed_data
        or "sync_interval_minutes" in form.changed_data
        or created
        and form.instance.auto_sync_enabled
    ):
        if not ctx.connection.allow_sheet_sync:
            raise PermissionDeniedError("Reconnect with the Google Sheet sync opt-in to change automatic sync.")
        hits.append({"reason": "Changes automatic schedule synchronization"})
    return hits
