"""Which generic writes are destructive: they need full access and an Admin's approval in I2G Admin.

``create_record`` and ``update_record`` run at write access, but a call that would make one of the changes below
stops before it saves anything and asks for an approval instead (``ToolContext.require_approval``); below full
access it is refused. Publication and changes to live content are also reviewed, including the
settings and records that take effect immediately.

A gate compares one stored value (an attname, so a foreign key compares pks) before the admin form ran and after
it; a gate without a field covers every new record of the model. Gates check changes only, unless ``on_create``
also checks a new record against the field's default. Deleting records requires full access.
A member's preview also names the account, and tells only the approving Admin when it is an Admin
(``bridge.members``).
"""

from collections.abc import Callable
from dataclasses import dataclass

from apps.core.services.db_tools.safe_orm import json_safe, record_repr

from ...core import FULL, WRITE
from ...members.admin_accounts import REMOVAL, REMOVAL_EFFECT
from ..bridge.members import update_review
from ..related.confirmation import REVIEW
from ..related.publication import prior_publication, publishing_changes

SHOWN_CHARS = 500


def changed(before, after) -> bool:
    return before != after


def switched_off(before, after) -> bool:
    """True → False, or a non-empty value emptied."""
    return bool(before) and not after


def switched_on(before, after) -> bool:
    return not before and bool(after)


def grew(before, after) -> bool:
    return (after or 0) > (before or 0)


@dataclass(frozen=True)
class Gate:
    reason: str
    field: str = ""
    test: Callable[[object, object], bool] = changed
    on_create: bool = False
    # A field that must be true before the write for the gate to apply (only a live redirect matters).
    only_if: str = ""


def new_record(reason: str) -> Gate:
    return Gate(reason, on_create=True)


GATES: dict[str, tuple[Gate, ...]] = {
    "authn.member": (Gate("Changes whether a member account can sign in", "is_active"),),
    "core.sitemaintenancecontrol": (
        Gate("Takes the public site offline (maintenance mode) or back online", "is_maintenance", on_create=True),
        Gate("Edits the public maintenance notice", "message", only_if="is_maintenance"),
    ),
    "projects.semester": (
        Gate("Unpublishes a semester's projects from the public site", "is_published", switched_off),
        Gate("Publishes a semester's projects on the public site", "is_published", switched_on, on_create=True),
    ),
    "cms.sponsoryear": (Gate("Hides a sponsor from a year of the public sponsor wall", "is_hidden", switched_on),),
    "cms.sponsor": (Gate("Hides a sponsor on the public site", "is_hidden", switched_on),),
    "cms.menu": (
        Gate("Takes a menu off the public site", "is_active", switched_off),
        Gate("Empties a public menu", "items", switched_off),
    ),
    "cms.footercontent": (
        Gate("Takes the footer off the public site", "is_active", switched_off),
        Gate("Empties the public footer", "content", switched_off),
    ),
    "cms.headerlink": (Gate("Takes a header link off the public site", "is_active", switched_off),),
    "cms.eventarchive": (
        Gate("Takes an archive off the public site", "is_active", switched_off),
        Gate("Changes the year of a public event URL", "year", only_if="is_active"),
        Gate("Changes the season of a public event URL", "season", only_if="is_active"),
    ),
    "cms.sitesettings": (
        Gate("Changes which Privacy/Legal Notice visitors see", "privacy_page"),
        Gate("Changes the external Privacy Statement link", "organization_privacy_url"),
        Gate("Changes the event archive index", "event_archive_index"),
        Gate("Changes the site's navigation menu", "header_menu"),
        Gate("Changes which page the site shows at /", "homepage_page"),
        Gate("Changes the site-wide CSS, which can hide any public content", "custom_css"),
    ),
    # A new redirect starts switched off (the add form cannot switch it on).
    "cms.routeredirect": (
        Gate("Switches a redirect on or off, which moves or breaks a public URL", "is_active"),
        Gate("Changes where a live redirect sends visitors", "destination_path", only_if="is_active"),
    ),
    "cms.cmsembedallowedhost": (
        new_record("Adds a host to the embed allowlist"),
        Gate("Changes a host on the embed allowlist", "hostname"),
        Gate("Turns a host on the embed allowlist on or off", "is_active"),
    ),
    "cms.newsfeedsource": (
        new_record("Adds an outside feed that publishes news on the site"),
        Gate("Changes the address of an outside news feed", "feed_url"),
        Gate("Turns an outside news feed on or off", "is_active"),
    ),
    "event.checkin": (Gate("Stops a check-in point accepting scans", "is_active", switched_off),),
    "event.currentprojectschedule": (
        Gate("Takes the project schedule off the public site", "is_active", switched_off),
        Gate("Hides the winners on the public schedule", "show_winners", switched_off),
    ),
    "event.event": (
        Gate("Closes the event's public registration", "registration_open", switched_off),
        Gate("Stops verifying registrants' phone numbers", "verify_phone", switched_off),
        Gate("Stops verifying registrants' secondary email addresses", "verify_secondary_email", switched_off),
        Gate("Makes the ticket emails' sign-in links reusable", "ticket_login_reusable", switched_on, on_create=True),
        Gate("Makes the ticket emails' sign-in links last longer", "ticket_login_validity_days", grew, on_create=True),
    ),
    "mail.emailcampaign": (
        Gate("Makes the campaign's sign-in links reusable", "login_link_reusable", switched_on, on_create=True),
        Gate("Makes the campaign's sign-in links last longer", "login_link_validity_days", grew, on_create=True),
    ),
    "mail.smscampaign": (
        Gate("Makes the campaign's sign-in links last longer", "link_validity_days", grew, on_create=True),
    ),
}


def _gates(model) -> tuple[Gate, ...]:
    return GATES.get(model._meta.label_lower, ())


def _stored(model, obj, name: str):
    field = model._meta.get_field(name)
    return field.get_default() if obj is None else getattr(obj, field.attname)


def before_values(model, obj) -> dict:
    """The gated fields' stored values before the write (their defaults for a new record). Take them before the
    admin form validates: ``is_valid`` writes the submitted values into ``obj``."""
    names = {name for gate in _gates(model) for name in (gate.field, gate.only_if) if name}
    return {name: _stored(model, obj, name) for name in names} | prior_publication(model, obj)


def tripped(model, before: dict, instance, *, created: bool) -> list[dict]:
    """``{"reason", "field", "from", "to"}`` for every gate this write trips (``instance``: the validated record)."""
    hits = []
    for gate in _gates(model):
        if created and not gate.on_create:
            continue
        if not gate.field:
            if created:
                hits.append({"reason": gate.reason})
            continue
        if gate.only_if and not before.get(gate.only_if):
            continue
        old, new = before.get(gate.field), _stored(model, instance, gate.field)
        if gate.test(old, new):
            hits.append({"reason": gate.reason, "field": gate.field, "from": _shown(old), "to": _shown(new)})
    return hits


def _shown(value):
    value = json_safe(value)
    if isinstance(value, str) and len(value) > SHOWN_CHARS:
        return value[:SHOWN_CHARS] + "…"
    return value


def require_approval(ctx, model, before: dict, form, *, created: bool, related: dict, confirmation=None) -> None:
    """Stop here, before the save, when the write is destructive and no Admin approved exactly this call."""
    instance = form.instance
    hits = tripped(model, before, instance, created=created)
    hits.extend(publishing_changes(ctx, form, before, created))
    if related.get("uploads") or related.get("clear"):
        hits.append({"reason": "Changes uploaded files through the admin form"})
    rows = related.get("inline_changes", [])
    if related.get("edits_public_rows") and not hits and not rows:
        hits.append({"reason": "Changes content on the public site"})
    if not hits and not rows and confirmation is None:
        return
    verb = "Create" if created else "Change"
    preview = {
        "action": f"{verb} {model._meta.verbose_name} {record_repr(instance)}",
        "model": model._meta.label,
        "pk": None if created else str(instance.pk),
        "changes": hits,
        **related,
    }
    if model._meta.label == "cms.SiteSettings":
        # Audit redaction treats any key containing "token" as sensitive. Show only validated design values.
        preview["design_changes"] = {
            key: form.cleaned_data[key] for key in form.changed_data if key.startswith("token__")
        }
    if not created:
        preview.update(update_review(model, instance, hits))
    if confirmation is not None:
        preview["form_review"] = confirmation
    reasons = [f"{hit['reason']}." for hit in hits + rows] or [REVIEW]
    ctx.require_approval(reasons, preview, access=FULL if hits or rows else WRITE)
    if preview.get(REMOVAL):
        ctx.mark_partial()
        ctx.note_side_effect(REMOVAL_EFFECT)
