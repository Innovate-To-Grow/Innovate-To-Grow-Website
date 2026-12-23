"""Settings changes shared by the admin pages and authenticated administrative tools."""


def activate_config(obj, *, update_fields=None):
    obj.is_active = True
    obj.save(update_fields=update_fields)


def save_sync_settings(config, enabled, minutes, maximum):
    config.auto_sync_enabled = enabled
    try:
        config.sync_interval_minutes = max(1, min(maximum, int(minutes)))
    except (ValueError, TypeError):
        pass
    config.save(update_fields=["auto_sync_enabled", "sync_interval_minutes", "updated_at"])
