from django.urls import path

from apps.cms.views.cms import (
    CMSEmbedHostsView,
    CMSHomepageView,
    CMSLivePreviewView,
    CMSPageView,
    CMSPreviewFetchView,
    SponsorWallView,
)
from apps.cms.views.event_archive import EventArchiveView
from apps.cms.views.layout import EmbedBlockView

urlpatterns = [
    path("embed-hosts/", CMSEmbedHostsView.as_view(), name="cms-embed-hosts"),
    path("live-preview/<uuid:page_id>/", CMSLivePreviewView.as_view(), name="cms-live-preview"),
    path("preview/<str:token>/", CMSPreviewFetchView.as_view(), name="cms-preview-fetch"),
    path("sponsors/", SponsorWallView.as_view(), name="cms-sponsor-wall"),
    path("event-archives/<slug:slug>/", EventArchiveView.as_view(), name="cms-event-archive"),
    path("homepage/", CMSHomepageView.as_view(), name="cms-homepage"),
    path("pages/", CMSPageView.as_view(), {"route_path": ""}, name="cms-page-root"),
    path("pages/<path:route_path>/", CMSPageView.as_view(), name="cms-page"),
    path("embed/<slug:embed_slug>/", EmbedBlockView.as_view(), name="cms-embed-block"),
]
