from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import ProjectControlModel


class SponsorYear(ProjectControlModel):
    """A year a sponsor is listed under on the sponsor wall."""

    class Source(models.TextChoices):
        SCAN = "scan", "Project scan"
        MANUAL = "manual", "Added by hand"

    sponsor = models.ForeignKey("cms.Sponsor", on_delete=models.CASCADE, related_name="years")
    year = models.PositiveIntegerField(validators=[MinValueValidator(1990), MaxValueValidator(2100)])
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    is_hidden = models.BooleanField(
        default=False,
        help_text="Hide the sponsor in this year only. Prefer this to deleting: a scan adds a deleted year back.",
    )

    class Meta:
        ordering = ["-year"]
        verbose_name = "Sponsor year"
        verbose_name_plural = "Sponsor years"
        constraints = [models.UniqueConstraint(fields=["sponsor", "year"], name="cms_sponsor_year_unique")]

    def __str__(self):
        return f"{self.sponsor} ({self.year})"
