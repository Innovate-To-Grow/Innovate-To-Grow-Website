from django.core.validators import URLValidator
from django.db import models
from django.db.models import Q

from apps.cms.models.media import IMAGE_ASSET_EXTENSIONS
from apps.core.models import ProjectControlModel


def image_assets():
    """Only image CMS assets can be a sponsor logo."""
    query = Q()
    for extension in IMAGE_ASSET_EXTENSIONS:
        query |= Q(file__iendswith=f".{extension}")
    return query


class Sponsor(ProjectControlModel):
    """One organization on the sponsor wall, with its logo; its years say where it appears."""

    name = models.CharField(
        max_length=200,
        help_text=(
            "Shown on the website. Renaming is safe: a scan finds this sponsor through its spellings, not this name."
        ),
    )
    logo = models.ForeignKey(
        "cms.CMSAsset",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sponsors",
        limit_choices_to=image_assets,
        help_text="An image CMS asset. Without one the website shows the first letter of the name.",
    )
    website = models.URLField(
        max_length=500,
        blank=True,
        default="",
        validators=[URLValidator(schemes=["http", "https"])],
        help_text="Optional. The full address, starting with https://",
    )
    is_hidden = models.BooleanField(
        default=False,
        db_index=True,
        help_text=(
            "Hide this sponsor from every year of the sponsor wall. A scan never un-hides it. "
            "Sponsors are hidden rather than deleted, so a scan does not add them back."
        ),
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "Sponsor"
        verbose_name_plural = "Sponsors"

    def __str__(self):
        return self.name
