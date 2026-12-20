"""A dry run of one schedule sync (``schedule_sync.sync_schedule``): what it would change, computed with the sync's own
parsing and matching, writing nothing."""

from .plan import ScheduleSyncPlan, plan_schedule_sync

__all__ = ["ScheduleSyncPlan", "plan_schedule_sync"]
