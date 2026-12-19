from django.conf import settings
from django.db import migrations, models

# The scopes of the retired i2g-admin CLI (/admin-api/): its route scope and its two per-view limits.
RETIRED_SCOPES = ("cli", "view-cli-read", "view-cli-write")
RETIRED_IDENTITY = "cli"
# A row still counted per CLI token that is not a retired scope gets its configured identity, else this one.
REPLACEMENT_IDENTITY = "member"
# The auth-sign-in description as 0039 seeded it, and the text it becomes (a row staff never saw changed).
OLD_SIGN_IN_DESCRIPTION = (
    "Password sign-in (site and admin), change-password, maintenance bypass, staff invitations and the CLI token "
    "exchange. Each identifier is also bounded by the sign-in lockout."
)
NEW_SIGN_IN_DESCRIPTION = (
    "Password sign-in (site and admin), change-password, maintenance bypass and staff invitations. Each identifier "
    "is also bounded by the sign-in lockout."
)


def retire_cli_request_limits(apps, schema_editor):
    """Delete the CLI scopes' policies and Smart states (no request is classified into them any more), move any
    other row off the retired "cli" identity, and drop the CLI from the seeded sign-in description."""
    Policy = apps.get_model("core", "RequestRateLimitPolicy")
    State = apps.get_model("core", "RequestRateLimitState")
    Policy.objects.filter(scope__in=RETIRED_SCOPES).delete()
    State.objects.filter(scope__in=RETIRED_SCOPES).delete()
    scopes = getattr(settings, "REQUEST_RATE_LIMITS", {}).get("scopes", {})
    for pk, scope in Policy.objects.filter(identity=RETIRED_IDENTITY).values_list("pk", "scope"):
        configured = scopes.get(scope, {}).get("identity")
        identity = configured if configured and configured != RETIRED_IDENTITY else REPLACEMENT_IDENTITY
        Policy.objects.filter(pk=pk).update(identity=identity)
    Policy.objects.filter(scope="auth-sign-in", description=OLD_SIGN_IN_DESCRIPTION).update(
        description=NEW_SIGN_IN_DESCRIPTION
    )


class Migration(migrations.Migration):
    """The i2g-admin CLI and its /admin-api/ surface are retired: the "cli" identity kind goes, and so do the rows of
    its request-limit scopes. Not reversible in data (the scopes no longer exist; a revert re-seeds them through
    ``RequestRateLimitPolicy.for_scope``)."""

    dependencies = [
        ("core", "0051_graph_exception_reference_admin"),
    ]

    operations = [
        migrations.AlterField(
            model_name="requestratelimitpolicy",
            name="identity",
            field=models.CharField(
                choices=[
                    ("member", "Signed-in member (never IP)"),
                    ("session", "Admin user"),
                    ("ip", "Signed-in user, else client IP"),
                    ("destination", "Code destination, else member"),
                    ("global", "Everyone together"),
                    ("view", "Kept by the view (see its description)"),
                ],
                default="ip",
                max_length=16,
                verbose_name="Counted per",
            ),
        ),
        migrations.RunPython(retire_cli_request_limits, migrations.RunPython.noop),
    ]
