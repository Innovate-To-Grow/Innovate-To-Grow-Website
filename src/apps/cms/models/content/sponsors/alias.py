from django.core.exceptions import ValidationError
from django.db import models

from apps.cms.services.sponsors.names import normalize_organization_name
from apps.core.models import ProjectControlModel


class SponsorAlias(ProjectControlModel):
    """A way an organization is written in the project sheets, and the sponsor it belongs to.

    Scans match project organizations to sponsors through these, ignoring case, punctuation and spacing.
    """

    sponsor = models.ForeignKey("cms.Sponsor", on_delete=models.CASCADE, related_name="aliases")
    spelling = models.CharField(max_length=255, help_text="The organization as a project sheet writes it.")
    normalized_name = models.CharField(max_length=255, unique=True, editable=False)

    class Meta:
        ordering = ["spelling"]
        verbose_name = "Sponsor spelling"
        verbose_name_plural = "Sponsor spellings"

    def __str__(self):
        return self.spelling

    def clean(self):
        super().clean()
        self.normalized_name = normalize_organization_name(self.spelling)
        if not self.normalized_name:
            raise ValidationError({"spelling": "Enter a name with at least one letter or digit."})
        taken = SponsorAlias.objects.filter(normalized_name=self.normalized_name).exclude(pk=self.pk)
        owner = taken.select_related("sponsor").first()
        if owner is not None:
            raise ValidationError(
                {"spelling": f'"{owner.spelling}" already matches this spelling, under sponsor "{owner.sponsor}".'}
            )

    def save(self, *args, **kwargs):
        self.normalized_name = normalize_organization_name(self.spelling)
        super().save(*args, **kwargs)
