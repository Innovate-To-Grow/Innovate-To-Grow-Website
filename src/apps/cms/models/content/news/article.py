from django.db import models

from apps.core.models import ProjectControlModel

from .feed_source import DEFAULT_SOURCE_KEY


class NewsArticle(ProjectControlModel):
    source = models.CharField(max_length=100, default=DEFAULT_SOURCE_KEY, db_index=True)
    source_guid = models.CharField(max_length=500, unique=True)
    title = models.CharField(max_length=500)
    source_url = models.URLField(max_length=1000)
    summary = models.TextField(blank=True, default="")
    image_url = models.URLField(max_length=1000, blank=True, default="")
    author = models.CharField(max_length=255, blank=True, default="")
    content = models.TextField(blank=True, default="")
    hero_image_url = models.URLField(max_length=1000, blank=True, default="")
    hero_caption = models.CharField(max_length=500, blank=True, default="")
    published_at = models.DateTimeField(db_index=True)
    raw_payload = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [
            models.Index(fields=["source", "source_guid"]),
        ]

    def __str__(self):
        return self.title
