"""Snapshot of the eleven public /events/ pages previously compiled into the SPA."""

from django.db import migrations

# Year, season, title, ordered classes (code, label, start, minutes, slot count, track labels).
ARCHIVES = [
    (
        2025,
        2,
        "Fall 2025 Event",
        [
            ("CAP", "Engineering Capstone", "1:00", 30, 6, ["AgTech", "FoodTech"]),
            ("CEE", "Civil & Environmental Engineering", "1:00", 30, 4, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "1:00", 20, 10, ["Tim Berners-Lee", "Grace Hopper"]),
        ],
    ),
    (
        2025,
        1,
        "Spring 2025 Event",
        [
            ("CAP", "Engineering Capstone", "1:00", 30, 7, ["AgTech", "FoodTech", "Precision"]),
            ("CEE", "Civil & Environmental Engineering", "1:00", 30, 7, ["Environment"]),
            (
                "CSE",
                "Software Engineering Capstone",
                "1:00",
                20,
                10,
                ["Alan Turing", "Ada Lovelace", "John von Neumann", "Joan Clarke"],
            ),
        ],
    ),
    (
        2024,
        2,
        "Fall 2024 Event",
        [
            ("CAP", "Engineering Capstone", "1:00", 30, 5, ["AgTech", "FoodTech", "Precision"]),
            ("CEE", "Civil & Environmental Engineering", "1:00", 30, 4, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "1:00", 20, 7, ["Ag-Food", "Data", "Industry"]),
        ],
    ),
    (
        2024,
        1,
        "Spring 2024 Event",
        [
            ("CAP", "Engineering Capstone", "1:00", 30, 6, ["Devices", "Precision", "AgTech", "Lab", "FoodTech"]),
            ("CSE", "Software Engineering Capstone", "1:00", 20, 9, ["Ag-Food", "Data", "Industry"]),
        ],
    ),
    (
        2023,
        2,
        "Fall 2023 Event",
        [
            ("CAP", "Engineering Capstone", "2:00", 30, 6, ["AgTech", "FoodTech", "Precision"]),
            ("CEE", "Civil & Environmental Engineering", "2:00", 30, 5, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "2:00", 20, 8, ["Ag-Food", "Data"]),
        ],
    ),
    (
        2023,
        1,
        "Spring 2023 Event",
        [
            ("CAP", "Engineering Capstone", "2:00", 30, 6, ["Health", "Mechanics", "AgTech", "Precision", "Food"]),
            ("CEE", "Civil & Environmental Engineering", "2:00", 30, 4, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "2:00", 20, 8, ["Ag-Food", "Data", "Industry"]),
        ],
    ),
    (
        2022,
        2,
        "Fall 2022 Event",
        [
            ("CAP", "Engineering Capstone", "12:30", 30, 6, ["AgTech", "FoodTech"]),
            ("CEE", "Civil & Environmental Engineering", "12:30", 30, 2, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "12:30", 20, 9, ["Ag-Food", "Data"]),
        ],
    ),
    (
        2022,
        1,
        "Spring 2022 Event",
        [
            ("CAP", "Engineering Capstone", "1:00", 30, 6, ["AgTech", "Process", "Safety", "System", "Waste"]),
            ("CEE", "Civil & Environmental Engineering", "1:00", 30, 2, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "1:00", 20, 8, ["Code", "Computer", "Data", "User"]),
        ],
    ),
    (
        2021,
        2,
        "Fall 2021 Event",
        [
            (
                "CAP",
                "Engineering Capstone",
                "1:00",
                30,
                6,
                ["AgEngineering", "AgTech", "FoodTech", "System", "TomatoTech", "Transportation"],
            ),
            ("CEE", "Civil & Environmental Engineering", "1:00", 30, 2, ["Environment"]),
            ("CSE", "Software Engineering Capstone", "1:00", 20, 8, ["Code", "Computer", "Data", "User"]),
        ],
    ),
    (
        2021,
        1,
        "Spring 2021 Event",
        [
            (
                "CAP",
                "Engineering Capstone",
                "11:00",
                30,
                6,
                ["AgEng", "AgTech", "Materials", "Process", "Tomato", "Transportation"],
            ),
            ("EngSL", "Engineering Service Learning", "11:00", 30, 2, ["Non-Profits"]),
        ],
    ),
    (
        2020,
        2,
        "Fall 2020 Event",
        [("CAP", "Engineering Capstone", "1:00", 30, 6, ["AgTech", "Food Processing", "New Products", "Energy"])],
    ),
]


def seed_archives(apps, schema_editor):
    alias = schema_editor.connection.alias
    archives = apps.get_model("cms", "EventArchive").objects.using(alias)
    sections = apps.get_model("cms", "EventArchiveClass").objects.using(alias)
    for year, season, title, classes in ARCHIVES:
        archive, created = archives.get_or_create(
            year=year, season=season, defaults={"title": title, "is_active": True}
        )
        if not created:
            continue
        for index, (code, label, start, minutes, count, tracks) in enumerate(classes):
            sections.create(
                archive=archive,
                code=code,
                label=label,
                display_order=index,
                start_time=start,
                slot_minutes=minutes,
                order_count=count,
                track_labels="\n".join(tracks),
            )


class Migration(migrations.Migration):
    dependencies = [("cms", "0040_event_archives")]
    operations = [migrations.RunPython(seed_archives, migrations.RunPython.noop)]
