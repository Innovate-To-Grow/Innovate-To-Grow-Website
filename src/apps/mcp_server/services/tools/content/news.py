"""D-9: ``cms_sync_news_feeds``, the news feed list's *Sync all active feeds* and a feed's *Sync this feed*. The same
sync (``apps.cms.services.news.sync_feed_sources``) reads the outside RSS feeds and the article pages they link to,
creates or updates the news articles and logs the run on each feed. It reads public feeds and sends nothing. A
rollback cannot undo it: the articles stay as synced, as the next scheduled sync would leave them anyway."""

from apps.cms.models import NewsFeedSource
from apps.cms.services.news import sync_feed_sources

from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ..core.admin_request import require_permission
from ..sheets.common import check_optional, require_admin, uuid_arg

SOURCE_ID = {"type": "string", "format": "uuid", "description": "One active feed; leave out to sync every active feed."}
NOT_UNDONE = "Synced the news feeds: a rollback leaves the articles the sync created or updated as they are."


def _sources(ctx, arguments):
    check_optional(arguments, {"source_id"})
    ma, request = require_admin(ctx, NewsFeedSource, "change")
    visible = ma.get_queryset(request)
    if arguments.get("source_id"):
        source = visible.filter(pk=uuid_arg(arguments, "source_id")).first()
        if source is None:
            raise ToolError("No news feed has that source_id.")
        if not source.is_active:
            raise ToolError(f"Feed '{source.name}' is not active. Nothing was synced.")
        sources = [source]
    else:
        sources = list(visible.filter(is_active=True).order_by("pk"))
        if not sources:
            raise ToolError("No active feed sources found. Nothing was synced.")
    for source in sources:
        require_permission(ma, request, "change", source)
    ctx.bind_rows(sources)
    return sources


def preview_sync(ctx, arguments):
    return {"feeds": [feed.name for feed in _sources(ctx, arguments)], "effect": NOT_UNDONE}


def sync_news_feeds(ctx, arguments: dict) -> dict:
    result = sync_feed_sources(_sources(ctx, arguments))
    ctx.note_side_effect(NOT_UNDONE)
    return {
        "feed_count": result["feed_count"],
        "created": result["created"],
        "updated": result["updated"],
        "feeds": [
            {
                "source_id": str(feed["source"].pk),
                "name": feed["source"].name,
                "created": feed["created"],
                "updated": feed["updated"],
                "errors": feed["errors"],
                "warnings": feed["warnings"],
                "duration_seconds": feed["duration_seconds"],
            }
            for feed in result["feeds"]
        ],
    }


register(
    Tool(
        name="cms_sync_news_feeds",
        title="Sync the news feeds now",
        description=(
            "Sync the site's news from its outside RSS feeds now, as I2G Admin's Sync all active feeds (or, with "
            "source_id, Sync this feed) does: new articles are added and changed ones updated, and each feed's sync "
            "log records the run. This can change public content." + APPROVAL_NOTE
        ),
        handler=sync_news_feeds,
        input_schema={"properties": {"source_id": SOURCE_ID}},
        access=FULL,
        preview=preview_sync,
        approval_reason="Publishes articles from the reviewed news sources. A rollback cannot undo the sync.",
        open_world=True,
    )
)
