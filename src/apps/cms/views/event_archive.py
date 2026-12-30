import re

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.cms.models import EventArchive
from apps.cms.serializers.event_archive import EventArchiveSerializer
from apps.core.models.academics.semester import SemesterSeason
from apps.core.utils.http_cache import public_json_response

SEASONS = {entry.name.lower(): entry.value for entry in SemesterSeason}


class EventArchiveView(APIView):
    """Public layout for one term. Only active archives have a public address."""

    rate_limit_scope = "public-read"
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, slug):
        match = re.fullmatch(r"([1-9][0-9]{3})-([a-z]+)", slug)
        if not match or match[2] not in SEASONS:
            raise NotFound()
        archive = get_object_or_404(
            EventArchive.objects.prefetch_related("classes"),
            year=int(match[1]),
            season=SEASONS[match[2]],
            is_active=True,
        )
        return public_json_response(request, EventArchiveSerializer(archive).data)
