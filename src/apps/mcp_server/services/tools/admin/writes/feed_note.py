"""The note ``update_record`` adds when it changed a news article that a news feed sync rewrites.

A feed sync matches its items to articles by guid and sets each article's feed fields back to the feed's values, then
replaces its text and hero image with the article page's (``apps.cms.services.news``), so an edit made over MCP lasts
only until that feed's next sync, as for the rows the project syncs rewrite. An article counts as the feed's when it
holds the feed item it came from (``raw_payload``) and its ``source`` names a configured feed.
"""

import functools

from apps.cms.models import NewsArticle, NewsFeedSource

NEWS_ARTICLE = NewsArticle._meta.label_lower
FEED_NOTE = (
    "This article comes from the news feed '{feed}'. Every sync of that feed (Sync this feed or Sync all active feeds "
    "in I2G Admin) sets its title, link, summary, image, author and date back to the feed's, and replaces its text and "
    "hero image with the article page's, so an edit to those fields lasts only until the next sync. Change the article "
    "at its source instead."
)


def feed_note(article) -> str | None:
    if not article.raw_payload:
        return None
    feed = NewsFeedSource.objects.filter(source_key=article.source).first()
    return FEED_NOTE.format(feed=feed.name) if feed is not None else None


def with_feed_note(handler):
    """``handler`` (``update_record``), whose result also carries the note when the record is a feed's article."""

    @functools.wraps(handler)
    def handle(ctx, arguments):
        result = handler(ctx, arguments)
        if str(arguments.get("model") or "").strip().lower() != NEWS_ARTICLE:
            return result
        article = NewsArticle.objects.filter(pk=result["pk"]).first()
        note = feed_note(article) if article is not None else None
        if note:
            result["note"] = f"{result['note']} {note}" if result.get("note") else note
        return result

    return handle
