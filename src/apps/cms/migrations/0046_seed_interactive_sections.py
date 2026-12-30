"""Carry over the page-specific text shown by the original interactive components."""

from django.core.cache import cache
from django.db import migrations, transaction

SECTIONS = {
    "/news": {"empty_message": "No news articles available."},
    "/event-registration": {"empty_message": "No event is currently accepting registrations."},
    "/current-projects": {
        "search_placeholder": "Project, team, organization, student…",
        "empty_heading": "No current projects yet",
        "empty_message": "This semester's projects appear here once the schedule is published. "
        "Older projects are in {past_projects_title}.",
    },
    "/presenting-teams": {
        "search_placeholder": "Project, team, organization, student…",
        "empty_heading": "No presenting teams yet",
        "empty_message": "Teams appear here once this semester's showcase schedule is published. "
        "Older projects are in {past_projects_title}.",
    },
    "/past-projects": {
        "search_placeholder": "Ask about past projects…",
        "section_intro": "Use AI to load matching past projects into this table, then check the projects "
        "you want and click Add to Curation.",
        "empty_message": "No search tables are open. Add a new table to start searching past projects.",
    },
    "/all-projects": {
        "search_placeholder": "Ask about projects…",
        "section_intro": "Use AI to load matching projects into this table, then check the projects "
        "you want and click Add to Curation.",
        "empty_message": "No search tables are open. Add a new table to start searching projects.",
    },
    "/schedule": {
        "section_heading": "Projects & Teams",
        "section_intro": "Click a team number above or search by title, organization, class, or track below.",
        "empty_message": "No projects available.",
    },
    "/subscribe": {
        "section_intro": "Manage your email and text message subscription preferences below.",
        "section_note": "These settings do not affect {site_short_name} event emails or account-related "
        "notifications—you will still receive those when applicable.",
    },
}


def seed_sections(apps, schema_editor):
    alias = schema_editor.connection.alias
    pages = apps.get_model("cms", "AppPageContent").objects.using(alias)
    for route, fields in SECTIONS.items():
        pages.filter(route=route, **dict.fromkeys(fields, "")).update(**fields)
    transaction.on_commit(lambda: cache.delete("layout:data"), using=alias)


class Migration(migrations.Migration):
    dependencies = [("cms", "0045_interactive_page_sections")]
    operations = [migrations.RunPython(seed_sections, migrations.RunPython.noop)]
