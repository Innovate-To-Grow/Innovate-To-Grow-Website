from rest_framework import serializers

from apps.cms.models import EventArchive, EventArchiveClass


class ArchiveClassSerializer(serializers.ModelSerializer):
    track_labels = serializers.ListField(source="tracks", child=serializers.CharField(), read_only=True)

    class Meta:
        model = EventArchiveClass
        fields = ("code", "label", "start_time", "slot_minutes", "order_count", "track_labels")
        read_only_fields = fields


class EventArchiveSerializer(serializers.ModelSerializer):
    classes = ArchiveClassSerializer(many=True, read_only=True)

    class Meta:
        model = EventArchive
        fields = ("year", "season", "title", "schedule_heading", "projects_heading", "classes")
        read_only_fields = fields
