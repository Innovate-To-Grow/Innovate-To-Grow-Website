"""The forms list: title, effective status, submitted responses, CMS pages that place the form, last update, links.

Every Admin sees every form here (titles, states and counts are not private). The Responses link appears only with
``view_responses`` on that form. Pages and the user's grants are read once per list page.
"""

from django.conf import settings as django_settings
from django.contrib.admin.views.main import ChangeList
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from unfold.decorators import display

from ...constants import LifecycleState
from ...models import DynamicFormGrant
from ...services.cms_link.placements import referencing_pages_by_slug
from ...services.lifecycle import effective_status
from ..common import EMPTY, form_change_url, local_time, responses_url

STATUS_COLORS = {"draft": "default", "scheduled": "info", "open": "success", "closed": "warning", "archived": "danger"}
PAGES_SHOWN = 3


def decorate_forms(request, forms) -> None:
    """Attach the CMS pages placing each form and the user's capabilities on it (``_df_pages``, ``_df_caps``)."""
    pages = referencing_pages_by_slug()
    rows = DynamicFormGrant.objects.filter(member_id=request.user.pk, form_id__in=[form.pk for form in forms])
    granted = {form_id: frozenset(caps or []) for form_id, caps in rows.values_list("form_id", "capabilities")}
    for form in forms:
        form._df_pages = pages.get(form.slug, [])
        form._df_caps = granted.get(form.pk, frozenset())


class FormChangeList(ChangeList):
    def get_results(self, request):
        super().get_results(request)
        decorate_forms(request, self.result_list)


def standalone_url(form) -> str:
    """The public ``/forms/<slug>`` page while the form has a published version and allows it."""
    frontend = (getattr(django_settings, "FRONTEND_URL", "") or "").rstrip("/")
    published = form.published_version_id and form.lifecycle_state != LifecycleState.ARCHIVED
    if not (frontend.startswith(("http://", "https://")) and published and form.allow_standalone_page):
        return ""
    return f"{frontend}/forms/{form.slug}"


class FormListColumnsMixin:
    @display(description="Status", label=STATUS_COLORS)
    def status_badge(self, obj):
        availability = effective_status(obj, submitted_count=getattr(obj, "submitted_count", None))
        return availability.status, availability.label

    @display(description="Responses", ordering="submitted_count")
    def responses_column(self, obj):
        return getattr(obj, "submitted_count", 0)

    @display(description="Pages")
    def pages_column(self, obj):
        pages = getattr(obj, "_df_pages", [])
        if not pages:
            return EMPTY
        links = format_html_join(
            ", ",
            '<a href="{}">{}</a> <span class="text-font-subtle-light dark:text-font-subtle-dark">{}</span>',
            (
                (reverse("admin:cms_cmspage_change", args=[page["page_id"]]), page["title"], page["route"])
                for page in pages[:PAGES_SHOWN]
            ),
        )
        more = len(pages) - PAGES_SHOWN
        return format_html("{} and {} more", links, more) if more > 0 else links

    @display(description="Updated", ordering="updated_at")
    def updated_column(self, obj):
        return local_time(obj.updated_at)

    @display(description="Links")
    def links_column(self, obj):
        links = [(form_change_url(obj.pk), "Builder", "")]
        if "view_responses" in getattr(obj, "_df_caps", frozenset()):
            links.append((responses_url(obj.pk), "Responses", ""))
        public = standalone_url(obj)
        if public:
            links.append((public, "Public page", "_blank"))
        return format_html_join(
            " · ",
            '<a href="{}" target="{}" rel="noopener">{}</a>',
            ((url, target or "_self", title) for url, title, target in links),
        )
