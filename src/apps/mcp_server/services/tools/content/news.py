"""D-9: ``cms_sync_news_feeds``, the news feed list's *Sync all active feeds* and a feed's *Sync this feed*. The same
sync (``apps.cms.services.news.sync_feed_sources``) reads the outside RSS feeds and the article pages they link to,
creates or updates the news articles and logs the run on each feed. It reads public feeds and sends nothing. A
rollback cannot undo it: the articles stay as synced, as the next scheduled sync would leave them anyway."""

from apps.cms.models import NewsFeedSource
from apps.cms.services.news import sync_feed_sources

from ..core import WRITE, Tool, ToolError, register
from ..sheets.common import check_fields, require_admin, uuid_arg

SOURCE_ID = {"type": "string", "format": "uuid", "description": "One active feed; leave out to sync every active feed."}
NOT_UNDONE = "Synced the news feeds: a rollback leaves the articles the sync created or updated as they are."


def sync_news_feeds(ctx, arguments: dict) -> dict:
    check_fields(arguments, set(arguments) & {"source_id"})
    require_admin(ctx, NewsFeedSource, "change")
    if arguments.get("source_id"):
        source = NewsFeedSource.objects.filter(pk=uuid_arg(arguments, "source_id")).first()
        if source is None:
            raise ToolError("No news feed has that source_id.")
        require_admin(ctx, NewsFeedSource, "change", source)
        if not source.is_active:
            raise ToolError(f"Feed '{source.name}' is not active. Nothing was synced.")
        sources = [source]
    else:
        sources = list(NewsFeedSource.objects.filter(is_active=True))
        if not sources:
            raise ToolError("No active feed sources found. Nothing was synced.")
    result = sync_feed_sources(sources)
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
            "log records the run. It only reads public feeds. A rollback cannot undo it."
        ),
        handler=sync_news_feeds,
        input_schema={"properties": {"source_id": SOURCE_ID}},
        access=WRITE,
        open_world=True,
    )
)
