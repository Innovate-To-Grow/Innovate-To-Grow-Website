"""Form-level rules shared by the model's ``clean()``, the admin and the lifecycle services.

The slug rule: a form's slug is its portable reference (CMS block data, import/export), so it may change only while
the form has never been published and no CMS block references it.
"""

import hashlib
import json

from django.db import transaction

from apps.cms.models import CMSBlock

from ...constants import (
    BLOCK_TYPE,
    DOMAIN_RE,
    MAX_EMAIL_DOMAINS,
    MEMBER_ACCESS_MODES,
    SLUG_MAX_LENGTH,
    SLUG_MESSAGE,
    SLUG_RE,
    AccessMode,
    AuditAction,
)
from .errors import LifecycleError

SLUG_LOCKED_MESSAGE = (
    "The slug cannot change after the form has been published or placed on a CMS page, because pages and exported "
    "files refer to it."
)
SLUG_TAKEN_MESSAGE = "Another form already uses this slug."


def normalize_slug(value) -> str:
    return str(value or "").strip().lower()


def slug_errors(slug: str) -> list[str]:
    if not slug:
        return ["Enter a slug."]
    if len(slug) > SLUG_MAX_LENGTH or not SLUG_RE.fullmatch(slug):
        return [SLUG_MESSAGE]
    return []


def normalize_domains(value) -> tuple[list[str], list[str]]:
    """Lower-cased, de-duplicated domains from a list (or a comma/space separated string), plus any errors."""
    raw = value.replace(",", " ").split() if isinstance(value, str) else value
    if raw is None:
        raw = []
    if not isinstance(raw, list | tuple):
        return [], ["Enter a list of email domains."]
    domains: list[str] = []
    for entry in raw:
        domain = str(entry or "").strip().lower().lstrip("@")
        if not domain:
            continue
        if not DOMAIN_RE.fullmatch(domain):
            return domains, [f"'{domain[:80]}' is not a valid email domain (for example 'ucmerced.edu')."]
        if domain not in domains:
            domains.append(domain)
    if len(domains) > MAX_EMAIL_DOMAINS:
        return domains, [f"Enter at most {MAX_EMAIL_DOMAINS} email domains."]
    return domains, []


def form_is_referenced(slug: str) -> bool:
    """Whether any CMS block (on any page, in any status) names this form."""
    return bool(slug) and CMSBlock.objects.filter(block_type=BLOCK_TYPE, data__form_slug=slug).exists()


def slug_is_locked(form) -> bool:
    """Whether the persisted slug of ``form`` is frozen (published once, or referenced by a CMS block)."""
    if form.pk is None:
        return False
    from apps.dynamic_forms.models import DynamicForm, DynamicFormVersion

    persisted = DynamicForm.objects.filter(pk=form.pk).values("slug", "first_published_at").first()
    if persisted is None:
        return False
    if persisted["first_published_at"] or DynamicFormVersion.objects.filter(form_id=form.pk).exists():
        return True
    return form_is_referenced(persisted["slug"])


def _persisted_slug(form):
    if form.pk is None:
        return None
    from apps.dynamic_forms.models import DynamicForm

    return DynamicForm.objects.filter(pk=form.pk).values_list("slug", flat=True).first()


def form_field_errors(form, *, check_published=True) -> dict[str, list[str]]:
    """Cross-field errors of a form's own fields (``DynamicForm.clean``); normalizes slug and domains in place.
    ``check_published`` also checks the access mode against the live version (``publish`` replaces that version)."""
    errors: dict[str, list[str]] = {}
    form.slug = normalize_slug(form.slug)
    persisted = _persisted_slug(form)
    if persisted is not None and persisted != form.slug and slug_is_locked(form):
        errors["slug"] = [SLUG_LOCKED_MESSAGE]
    if form.opens_at and form.closes_at and form.closes_at <= form.opens_at:
        errors["closes_at"] = ["The closing time must be after the opening time."]
    if form.max_responses is not None and form.max_responses < 1:
        errors["max_responses"] = ["Enter at least 1, or leave this blank for no limit."]
    domains, domain_errors = normalize_domains(form.allowed_email_domains)
    form.allowed_email_domains = domains
    if domain_errors:
        errors["allowed_email_domains"] = domain_errors
    elif form.access_mode == AccessMode.RESTRICTED and not domains:
        errors["allowed_email_domains"] = ["Restricted forms need at least one allowed email domain."]
    member_only = member_only_features(form) if check_published and form.access_mode not in MEMBER_ACCESS_MODES else []
    if member_only:
        errors["access_mode"] = [
            f"The published version uses {', '.join(member_only)}, which need Login Required or Restricted access. "
            "Publish a version without them before changing the access mode."
        ]
    return errors


def member_only_features(form) -> list[str]:
    """What the PUBLISHED version needs a signed-in respondent for (access mode is not versioned)."""
    from apps.dynamic_forms.models import DynamicFormVersion

    if form.published_version_id is None:
        return []
    # Version rows are written only by ``publish`` from validated, normalized questions and settings.
    version = DynamicFormVersion.objects.filter(pk=form.published_version_id).values("schema", "settings").first()
    items = ((version or {}).get("schema") or {}).get("items") or []
    settings = (version or {}).get("settings") or {}
    checks = (
        ("account-linked questions", any(item.get("source") == "member_profile" for item in items)),
        ("one response per account", (settings.get("submission_limit") or {}).get("mode") == "one_per_account"),
        ("save and resume", settings.get("allow_save_resume") is True),
        ("response editing", settings.get("allow_response_editing") is True),
    )
    return [name for name, used in checks if used]


def set_slug(form, new_slug, *, actor=None):
    """Change a form's slug, enforcing the slug rule under the form's row lock. Returns the refreshed form."""
    from apps.dynamic_forms.models import DynamicForm

    slug = normalize_slug(new_slug)
    problems = slug_errors(slug)
    if problems:
        raise LifecycleError(problems[0], code="invalid_slug", errors={"slug": problems})
    with transaction.atomic():
        locked = DynamicForm.objects.select_for_update().get(pk=form.pk)
        if locked.slug != slug:
            _apply_slug(locked, slug, actor)
    form.refresh_from_db()
    return form


def _apply_slug(locked, slug, actor):
    from apps.dynamic_forms.models import DynamicForm

    from .audit import record

    if slug_is_locked(locked):
        raise LifecycleError(SLUG_LOCKED_MESSAGE, code="slug_locked", errors={"slug": [SLUG_LOCKED_MESSAGE]})
    if DynamicForm.objects.filter(slug=slug).exclude(pk=locked.pk).exists():
        raise LifecycleError(SLUG_TAKEN_MESSAGE, code="slug_taken", errors={"slug": [SLUG_TAKEN_MESSAGE]})
    locked.slug = slug
    locked.updated_by = actor
    locked.save(update_fields=["slug", "updated_by", "updated_at"])
    record(AuditAction.FORM_UPDATED, actor=actor, form=locked, details={"changed": ["slug"]})


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def schema_digest(schema) -> str:
    """sha256 hex of the canonical JSON of a version schema (``{"items": [...], "title": ..., "description": ...}``)."""
    return hashlib.sha256(canonical_json(schema).encode("utf-8")).hexdigest()


def published_items(form) -> list[dict]:
    """Every question that ever appeared in a published version (latest wording per id), oldest first."""
    from apps.dynamic_forms.models import DynamicFormVersion

    by_id: dict[str, dict] = {}
    for schema in (
        DynamicFormVersion.objects.filter(form_id=form.pk).order_by("number").values_list("schema", flat=True)
    ):
        for item in (schema or {}).get("items") or []:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                by_id[item["id"]] = item
    return list(by_id.values())
