"""University links in the header's blue bar (desktop) and the phone menu: Directory, Apply, Give."""

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import ProjectControlModel

ALLOWED_URL_PREFIXES = ("https://", "http://", "mailto:", "/")


def validate_header_link_url(value):
    """Accept absolute http(s)/mailto links and site paths; refuse `javascript:` and protocol-relative URLs."""
    url = (value or "").strip()
    if url.startswith("//") or url.startswith("/\\") or not url.startswith(ALLOWED_URL_PREFIXES):
        raise ValidationError("Enter a full https:// address, a mailto: link, or a site path starting with /.")


class HeaderLink(ProjectControlModel):
    """One link in the header's university links, served in order by ``/layout/``."""

    label = models.CharField(max_length=50, help_text="Text shown in the header, e.g. 'Directory'.")
    url = models.CharField(
        max_length=500,
        validators=[validate_header_link_url],
        help_text="Full https:// address, a mailto: link, or a site path such as /about.",
    )
    sort_order = models.PositiveIntegerField(default=0, help_text="Lower numbers are shown first.")
    open_in_new_tab = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, help_text="Only active links are shown on the site.")

    class Meta:
        db_table = "cms_headerlink"
        ordering = ["sort_order", "created_at"]
        verbose_name = "Header Link"
        verbose_name_plural = "Header Links"

    def __str__(self):
        return self.label
