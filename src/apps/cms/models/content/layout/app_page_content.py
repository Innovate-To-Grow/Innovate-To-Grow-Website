"""Editable copy on interactive routes that cannot be claimed by a CMSPage."""

from django.db import models

from apps.cms.app_routes import APP_PAGE_ROUTES
from apps.core.models import ProjectControlModel

# The editor and public response use the same set of optional fields for each type of page.
_CURRENT_PROJECTS = ("Project list", ("search_placeholder", "empty_heading", "empty_message"))
_CATALOG = ("Search tables", ("search_placeholder", "section_intro", "empty_message"))
APP_PAGE_SECTIONS = {
    "/current-projects": _CURRENT_PROJECTS,
    "/presenting-teams": _CURRENT_PROJECTS,
    "/past-projects": _CATALOG,
    "/all-projects": _CATALOG,
    "/news": ("When there are no articles", ("empty_message",)),
    "/event-registration": ("When registration is closed", ("empty_message",)),
    "/schedule": ("Projects table", ("section_heading", "section_intro", "empty_message")),
    "/subscribe": ("Manage subscriptions after sign-in", ("section_intro", "section_note")),
}


class AppPageContent(ProjectControlModel):
    route = models.CharField(
        max_length=100,
        unique=True,
        choices=[(r["url"], r["title"]) for r in APP_PAGE_ROUTES],
    )
    title = models.CharField(max_length=200, help_text="Page heading and browser tab title.")
    intro = models.TextField(max_length=2000, blank=True, help_text="Introductory paragraph. Blank hides it.")
    meta_description = models.CharField(
        max_length=500,
        blank=True,
        help_text="Search description. Blank uses the site default.",
    )
    section_heading = models.CharField("Heading", max_length=200, blank=True, db_default="")
    section_intro = models.TextField("Instructions", max_length=1000, blank=True, db_default="")
    section_note = models.TextField("Note", max_length=1000, blank=True, db_default="")
    search_placeholder = models.CharField(max_length=200, blank=True, db_default="")
    empty_heading = models.CharField("Empty list heading", max_length=200, blank=True, db_default="")
    empty_message = models.TextField("Empty list message", max_length=1000, blank=True, db_default="")

    class Meta:
        ordering = ["route"]
        verbose_name = "app page"
        verbose_name_plural = "app pages"

    def __str__(self):
        return f"{self.title} ({self.route})"
