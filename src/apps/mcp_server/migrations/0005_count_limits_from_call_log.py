from django.db import migrations, models

ROWS_SCOPE = "view-mcp-rows"
# The records budget's policy row as it was seeded, and what it is now that the budget is per Admin (D-14).
SEEDED = {
    "label": "MCP records read, per connection",
    "description": "New. Per MCP connection: records the read tools return (keeps bulk exports in I2G Admin).",
    "manual_requests": 1000,
}
PER_ADMIN = {
    "label": "MCP records read, per Admin",
    "description": (
        "Per Admin, over all their MCP connections: records the read tools returned in the last hour (keeps bulk "
        "exports in I2G Admin). One-record reads still run once it is spent."
    ),
    "manual_requests": 1050,
}


def _replace(apps, old: dict, new: dict) -> None:
    """Each seeded value staff never changed becomes the new one; anything staff set stays."""
    Policy = apps.get_model("core", "RequestRateLimitPolicy")
    for field, value in old.items():
        Policy.objects.filter(scope=ROWS_SCOPE, **{field: value}).update(**{field: new[field]})


def per_admin_budget(apps, schema_editor):
    _replace(apps, SEEDED, PER_ADMIN)


def per_connection_budget(apps, schema_editor):
    _replace(apps, PER_ADMIN, SEEDED)


class Migration(migrations.Migration):
    """MCP limits are counted from the call log (D-13): each call stores the records it read, and the limits count a
    connection's calls and an Admin's records in a recent window through two indexes."""

    dependencies = [
        ("core", "0052_retire_cli_request_limits"),
        ("mcp_server", "0004_sheet_sync_and_job_links"),
    ]

    operations = [
        migrations.AddField(
            model_name="mcpcalllog",
            name="rows_read",
            field=models.PositiveIntegerField(
                db_default=0,
                default=0,
                help_text="Records a successful read returned (the hourly records budget sums them).",
            ),
        ),
        migrations.AddIndex(
            model_name="mcpcalllog",
            index=models.Index(fields=["connection", "created_at"], name="mcp_call_connection_time"),
        ),
        migrations.AddIndex(
            model_name="mcpcalllog",
            index=models.Index(fields=["actor", "created_at"], name="mcp_call_actor_time"),
        ),
        migrations.RunPython(per_admin_budget, per_connection_budget),
    ]
