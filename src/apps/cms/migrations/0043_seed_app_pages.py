"""Move the original route headings, introductions and search copy into the CMS."""

from django.db import migrations

PAGES = [
    ("/news", "News", "", ""),
    (
        "/current-projects",
        "Current Projects",
        "Browse this semester's {site_name} projects. Search by project title, team, organization, industry or student name, and open a project to read its abstract and team members.",
        "This semester's {site_name} student projects at {organization_name}'s School of Engineering: teams, partner organizations and abstracts.",
    ),
    (
        "/presenting-teams",
        "Presenting Teams",
        "Teams presenting at this semester's {site_name} showcase. Search by project title, team, organization, industry or student name, and open a project to read its abstract and team members.",
        "The student teams presenting at this semester's {site_name} showcase at {organization_name}, with their projects and partner organizations.",
    ),
    (
        "/past-projects",
        "Past Projects",
        "Search past {site_name} projects, check the ones you want, and collect them into a curation. Save it to keep it and share it with a link, or export it.",
        "Search the archive of past {site_name} student projects at {organization_name}, and collect them into lists to save, share or export.",
    ),
    (
        "/all-projects",
        "All Projects",
        "Search every {site_name} project, this semester's teams and the archive, check the ones you want, and collect them into a curation. Save it to keep it and share it with a link, or export it.",
        "Search every {site_name} student project at {organization_name}, this semester's teams and the archive, and collect them into lists to save, share or export.",
    ),
    ("/schedule", "Event Schedule", "", ""),
    ("/event-registration", "Event Registration", "", ""),
    ("/subscribe", "Subscriptions", "Subscribe to receive updates and announcements from {site_name}.", ""),
]


def seed_pages(apps, schema_editor):
    pages = apps.get_model("cms", "AppPageContent").objects.using(schema_editor.connection.alias)
    for route, title, intro, description in PAGES:
        pages.get_or_create(route=route, defaults={"title": title, "intro": intro, "meta_description": description})


class Migration(migrations.Migration):
    dependencies = [("cms", "0042_editable_app_pages")]
    operations = [migrations.RunPython(seed_pages, migrations.RunPython.noop)]
