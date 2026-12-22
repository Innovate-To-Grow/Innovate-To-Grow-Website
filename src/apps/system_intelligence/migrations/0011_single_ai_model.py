"""One AI provider and model for every System Intelligence feature.

The config had a Default AI provider/model (admin chat, scam review) and an optional Public Assistant provider/model
override (public chat, past-project AI search). The admin chat is gone, so the setting the public assistant uses is
kept: a config with a Public Assistant model keeps that provider and model; any other keeps its Default ones. The
admin chat's own settings (system prompt, max tokens, temperature) are dropped.
"""

import django.db.models.deletion
from django.db import migrations, models


def keep_public_assistant_model(apps, schema_editor):
    Config = apps.get_model("system_intelligence", "SystemIntelligenceConfig")
    for config in Config.objects.exclude(public_assistant_model_id=""):
        model_id = (config.public_assistant_model_id or "").strip()
        if not model_id:
            continue
        config.default_model_id = model_id
        config.default_provider_id = config.public_assistant_provider_id
        config.save(update_fields=["default_model_id", "default_provider"])


class Migration(migrations.Migration):
    dependencies = [("system_intelligence", "0010_llm_providers")]

    operations = [
        migrations.RunPython(keep_public_assistant_model, migrations.RunPython.noop),
        migrations.RemoveField(model_name="systemintelligenceconfig", name="public_assistant_model_id"),
        migrations.RemoveField(model_name="systemintelligenceconfig", name="public_assistant_provider"),
        migrations.RemoveField(model_name="systemintelligenceconfig", name="system_prompt"),
        migrations.RemoveField(model_name="systemintelligenceconfig", name="max_tokens"),
        migrations.RemoveField(model_name="systemintelligenceconfig", name="temperature"),
        migrations.RenameField(model_name="systemintelligenceconfig", old_name="default_model_id", new_name="model_id"),
        migrations.RenameField(model_name="systemintelligenceconfig", old_name="default_provider", new_name="provider"),
        migrations.AlterField(
            model_name="systemintelligenceconfig",
            name="model_id",
            field=models.CharField(
                blank=True,
                default="us.anthropic.claude-sonnet-4-20250514-v1:0",
                help_text="The one model every System Intelligence feature uses: a Bedrock model or inference "
                "profile ID, or the provider's model name.",
                max_length=256,
                verbose_name="AI Model",
            ),
        ),
        migrations.AlterField(
            model_name="systemintelligenceconfig",
            name="provider",
            field=models.ForeignKey(
                blank=True,
                help_text="Provider of the AI Model, for every System Intelligence feature (public assistant, "
                "past-project AI search, inbox scam review). Blank uses Amazon Bedrock with the active AWS Credential "
                "Config.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="system_intelligence.llmproviderconfig",
                verbose_name="AI Provider",
            ),
        ),
    ]
