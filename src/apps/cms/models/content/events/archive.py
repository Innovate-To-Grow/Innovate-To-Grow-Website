"""Editorial layout of archived presentation grids. Project rows remain in the projects catalog."""

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from apps.core.models import ProjectControlModel
from apps.core.models.academics.semester import SemesterSeason


class EventArchive(ProjectControlModel):
    year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1000), MaxValueValidator(9999)])
    season = models.PositiveSmallIntegerField(choices=SemesterSeason.choices)
    title = models.CharField(max_length=300)
    is_active = models.BooleanField(default=False, help_text="Publish this archive at /events/YYYY-season.")
    schedule_heading = models.CharField(max_length=200, default="Presentation Schedule")
    projects_heading = models.CharField(max_length=200, default="Projects & Teams")

    class Meta:
        ordering = ["-year", "-season"]
        constraints = [models.UniqueConstraint(fields=["year", "season"], name="cms_unique_event_archive_term")]

    def __str__(self):
        return self.title

    @property
    def route(self):
        return f"/events/{self.year}-{SemesterSeason(self.season).name.lower()}"


class EventArchiveClass(ProjectControlModel):
    archive = models.ForeignKey(EventArchive, on_delete=models.CASCADE, related_name="classes")
    display_order = models.PositiveSmallIntegerField(default=0, help_text="Classes share track numbers, in this order.")
    code = models.CharField(max_length=32, help_text="Class code in the archive project rows.")
    label = models.CharField(max_length=255)
    start_time = models.CharField(
        max_length=5,
        validators=[RegexValidator(r"^(?:0?[1-9]|1[0-2]):[0-5][0-9]\Z", "Enter a 12-hour time such as 1:00.")],
    )
    slot_minutes = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(1440)])
    order_count = models.PositiveSmallIntegerField(
        verbose_name="Number of time slots", validators=[MinValueValidator(1), MaxValueValidator(144)]
    )
    track_labels = models.TextField(help_text="One track name per line, in schedule order.")

    class Meta:
        ordering = ["display_order", "code"]
        constraints = [models.UniqueConstraint(fields=["archive", "code"], name="cms_unique_event_archive_class")]
        verbose_name = "presentation class"
        verbose_name_plural = "presentation classes"

    def __str__(self):
        return self.label

    @property
    def tracks(self):
        return [label.strip() for label in (self.track_labels or "").splitlines() if label.strip()]

    def clean(self):
        super().clean()
        if not self.tracks or len(self.tracks) > 100:
            raise ValidationError({"track_labels": "Enter between 1 and 100 track names."})
