"""Sample Dynamic Form content for ``seed_admin_e2e``: the published public form "E2E Project Proposal" and two
published CMS pages that place it (``/e2e-forms-a`` once, ``/e2e-forms-b`` twice, a repeated block).

Every record is upserted by its natural key. A second run changes nothing: the draft is saved only when it differs
from the seed design, and ``publish`` reuses the live version when its schema and settings are unchanged. A form an
E2E run edited (a new question, a new version) is put back to the seed design and republished.
"""

from apps.cms.models import CMSBlock, CMSPage
from apps.dynamic_forms.access import grant_all
from apps.dynamic_forms.constants import AccessMode, LifecycleState
from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.services.lifecycle import (
    create_form,
    publish,
    reopen,
    save_draft,
    unarchive,
    validate_draft_payload,
)
from apps.dynamic_forms.services.lifecycle.rules import schema_digest

E2E_FORM_SLUG = "e2e-project-proposal"
E2E_FORM_TITLE = "E2E Project Proposal"
E2E_CONFIRMATION = "Thanks! Your E2E project proposal was received."
# (slug, route, title, sort orders of the dynamic_form blocks)
E2E_FORM_PAGES = (
    ("e2e-forms-a", "/e2e-forms-a", "E2E Forms A", (0,)),
    ("e2e-forms-b", "/e2e-forms-b", "E2E Forms B", (0, 1)),
)


def _question(item_id, type_, label, *, required=False, config=None) -> dict:
    return {
        "id": item_id,
        "type": type_,
        "label": label,
        "help_text": "",
        "placeholder": "",
        "required": required,
        "default": None,
        "error_message": "",
        "config": config or {},
        "source": "user_input",
        "account": {"profile_field": None, "allow_inline_edit": True},
        "verification": {"mode": "none", "accept_account_verified": True},
    }


def e2e_form_items() -> list[dict]:
    """The seed questions (deterministic ids, so browser tests can rely on them)."""
    tracks = [{"id": "opt_research", "label": "Research"}, {"id": "opt_industry", "label": "Industry"}]
    consent = {"statement": "I confirm that this proposal may be shared with the review committee."}
    return [
        _question("q_title", "short_text", "Project title", required=True),
        _question("q_summary", "paragraph", "Summary"),
        _question("q_contact", "email", "Contact email"),
        _question("q_track", "single_choice", "Track", config={"options": tracks}),
        _question("q_proposal", "file_upload", "Proposal", config={"allowed_types": ["pdf", "docx"], "max_files": 1}),
        _question("q_consent", "consent", "Consent", required=True, config=consent),
    ]


def e2e_form_settings() -> dict:
    return {"confirmation": {"type": "message", "message": E2E_CONFIRMATION, "redirect_url": ""}}


class DynamicFormSampleMixin:
    def _upsert_sample_dynamic_form(self, member):
        form = DynamicForm.objects.filter(slug=E2E_FORM_SLUG).first()
        if form is None:
            form = create_form(
                actor=member,
                slug=E2E_FORM_SLUG,
                title=E2E_FORM_TITLE,
                description="Seeded by seed_admin_e2e for browser tests.",
                access_mode=AccessMode.PUBLIC,
            )
        form = self._restore_e2e_form_state(form, member)
        items, settings = validate_draft_payload(form, items=e2e_form_items(), settings=e2e_form_settings())
        if form.draft_schema.get("items") != items or form.draft_settings != settings:
            form = save_draft(form, items=items, settings=settings, expected_revision=form.draft_revision, actor=member)
        live = form.published_version
        published = {"items": items, "title": form.title, "description": form.description}
        is_live = live is not None and live.schema_digest == schema_digest(published)
        if not (is_live and live.settings == settings and form.lifecycle_state == LifecycleState.PUBLISHED):
            publish(form, member, expected_revision=None)
        grant_all(form, member, granted_by=member)
        form.refresh_from_db()
        self._upsert_sample_form_pages(form)
        return form

    def _restore_e2e_form_state(self, form, member):
        if form.lifecycle_state == LifecycleState.ARCHIVED:
            unarchive(form, member)
            form.refresh_from_db()
        if form.lifecycle_state == LifecycleState.CLOSED:
            reopen(form, member)
            form.refresh_from_db()
        return form

    def _upsert_sample_form_pages(self, form):
        for slug, route, title, sort_orders in E2E_FORM_PAGES:
            page = CMSPage.objects.filter(slug=slug).first() or CMSPage(slug=slug)
            if (page.route, page.title, page.status) != (route, title, "published"):
                page.route, page.title, page.status = route, title, "published"
                page.full_clean()
                page.save()
            page.blocks.exclude(sort_order__in=sort_orders, block_type="dynamic_form").delete()
            for sort_order in sort_orders:
                self._upsert_form_block(page, sort_order, form.slug)

    def _upsert_form_block(self, page, sort_order, form_slug):
        data = {"form_slug": form_slug, "show_title": True, "show_description": True, "width": "standard"}
        data["show_progress"] = True
        block = page.blocks.filter(sort_order=sort_order).first() or CMSBlock(page=page, sort_order=sort_order)
        if block.block_type == "dynamic_form" and block.data == data:
            return block
        block.block_type, block.data = "dynamic_form", data
        block.full_clean()
        block.save()
        return block
