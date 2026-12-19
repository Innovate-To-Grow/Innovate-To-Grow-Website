"""Factories for dynamic forms tests: valid sample questions, forms, published versions and CMS placements."""

import uuid

from apps.cms.models import CMSBlock, CMSPage
from apps.dynamic_forms.access import grant_all
from apps.dynamic_forms.models import DynamicForm


def question(item_id="q_title", type_="short_text", label="Project title", **overrides) -> dict:
    """One question item in the builder's shape (section 3.1 of the design), valid as given."""
    item = {
        "id": item_id,
        "type": type_,
        "label": label,
        "help_text": "",
        "placeholder": "",
        "required": False,
        "default": None,
        "error_message": "",
        "config": {},
        "source": "user_input",
        "account": {"profile_field": None, "allow_inline_edit": True},
        "verification": {"mode": "none", "accept_account_verified": True},
    }
    item.update(overrides)
    return item


def layout(item_id="sec_intro", type_="section", label="About the project", text="") -> dict:
    return {"id": item_id, "type": type_, "label": label, "text": text}


def choice_options(*labels) -> list[dict]:
    labels = labels or ("Option A", "Option B")
    return [{"id": f"opt_{chr(ord('a') + index)}", "label": label} for index, label in enumerate(labels)]


def sample_items() -> list[dict]:
    """A small valid form: a section, a required short answer, a paragraph and a single choice."""
    return [
        layout(),
        question("q_title", "short_text", "Project title", required=True),
        question("q_summary", "paragraph", "Summary"),
        question("q_track", "single_choice", "Track", config={"options": choice_options()}),
    ]


def make_form(*, slug=None, title="Project Proposal", owner=None, items=None, settings=None, **fields) -> DynamicForm:
    """A draft form with ``sample_items()`` (or ``items``). ``owner`` also receives every capability."""
    form = DynamicForm.objects.create(
        slug=slug or f"form-{uuid.uuid4().hex[:10]}",
        title=title,
        draft_schema={"items": sample_items() if items is None else items},
        draft_settings=settings or {},
        owner=owner,
        created_by=owner,
        updated_by=owner,
        **fields,
    )
    if owner is not None:
        grant_all(form, owner, granted_by=owner)
    return form


def publish_form(form, actor=None):
    """Publish ``form``'s current draft through the real lifecycle service and return the version."""
    from apps.dynamic_forms.services.lifecycle import publish

    return publish(form, actor, expected_revision=form.draft_revision)


def make_published_form(**kwargs):
    """``(form, version)`` for a published, open form."""
    actor = kwargs.get("owner")
    form = make_form(**kwargs)
    version = publish_form(form, actor)
    form.refresh_from_db()
    return form, version


def make_page(*, route="/apply", status="published", title=None, slug=None) -> CMSPage:
    name = route.strip("/").replace("/", "-") or "home"
    return CMSPage.objects.create(
        slug=slug or f"{name}-{uuid.uuid4().hex[:6]}", route=route, title=title or f"Page {name}", status=status
    )


def place_form(form, page=None, *, sort_order=0, **options) -> CMSBlock:
    """A ``dynamic_form`` block for ``form`` on ``page`` (a new published page at /apply by default)."""
    page = page or make_page()
    return CMSBlock.objects.create(
        page=page, block_type="dynamic_form", sort_order=sort_order, data={"form_slug": form.slug, **options}
    )
