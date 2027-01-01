from django.core.validators import URLValidator
from django.db import models

from apps.cms.models.media import image_assets

from .design_tokens import default_design_tokens


class SiteSettings(models.Model):
    """Singleton model for site-wide settings like homepage selection.

    This intentionally extends plain models.Model instead of ProjectControlModel.
    The pk=1 singleton pattern (enforced in save()) is incompatible with UUID
    primary keys, soft-delete, and versioning provided by ProjectControlModel.
    A single-row settings table does not need those features.
    """

    IMAGE_FIELDS = ("organization_logo", "site_logo", "compact_logo", "site_icon")

    site_name = models.CharField(
        max_length=120,
        blank=True,
        default="Innovate to Grow",
        db_default="Innovate to Grow",
        help_text="Site name for browser tabs, Open Graph and the home link. Blank uses the name in the site HTML.",
    )
    site_short_name = models.CharField(
        max_length=48,
        blank=True,
        default="I2G",
        db_default="I2G",
        help_text="Short name in sign-in and subscription messages. Blank uses the full site name.",
    )
    meta_description = models.CharField(
        max_length=500,
        blank=True,
        default="",
        db_default="",
        help_text="Default search description for pages without their own. Blank uses the site HTML.",
    )
    organization_name = models.CharField(
        max_length=120,
        blank=True,
        default="UC Merced",
        db_default="UC Merced",
        help_text="Accessible name of the organization logo and header links.",
    )
    organization_url = models.URLField(
        max_length=500,
        blank=True,
        default="https://www.ucmerced.edu",
        db_default="https://www.ucmerced.edu",
        validators=[URLValidator(schemes=["http", "https"])],
        help_text="Where the organization logo links. Leave blank to show the logo without a link.",
    )
    privacy_page = models.ForeignKey(
        "cms.CMSPage",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Published Privacy/Legal Notice linked from account and form screens. Blank uses /privacy.",
    )
    organization_privacy_url = models.URLField(
        max_length=500,
        blank=True,
        default="https://www.ucmerced.edu/privacy-statement",
        db_default="https://www.ucmerced.edu/privacy-statement",
        validators=[URLValidator(schemes=["https"])],
        help_text="Organization's HTTPS Privacy Statement. Blank keeps the original privacy statement link.",
    )
    organization_logo = models.ForeignKey(
        "cms.CMSAsset",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        limit_choices_to=image_assets,
        help_text="Image on the left of the header. Blank uses the bundled wordmark.",
    )
    site_logo = models.ForeignKey(
        "cms.CMSAsset",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        limit_choices_to=image_assets,
        help_text="Main header image. Blank uses the bundled logo.",
    )
    compact_logo = models.ForeignKey(
        "cms.CMSAsset",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        limit_choices_to=image_assets,
        help_text="Square logo for phones and the pinned menu. Defaults to the site logo.",
    )
    site_icon = models.ForeignKey(
        "cms.CMSAsset",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        limit_choices_to=image_assets,
        help_text="Square browser tab icon. Blank uses the bundled icon.",
    )
    header_menu = models.ForeignKey(
        "cms.Menu",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Menu for desktop and phone. If blank or inactive, the first active menu by display name is used.",
    )
    show_header_date = models.BooleanField(
        default=True,
        db_default=True,
        help_text="Show the visitor's local date when it fits in the menu bar.",
    )
    event_archive_index = models.ForeignKey(
        "cms.CMSPage",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Published page linked from archive pages. Blank uses /past-events.",
    )
    homepage_page = models.ForeignKey(
        "cms.CMSPage",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text='Published CMS page to render at "/". Leave blank to use the published "/" page.',
    )
    design_tokens = models.JSONField(
        default=default_design_tokens,
        help_text="Structured design tokens (colors, typography, layout) served to the frontend as CSS custom properties.",
    )
    custom_css = models.TextField(
        blank=True,
        default="",
        help_text=(
            "Site-wide CSS served after every bundled stylesheet (cascade layer itg.overrides), so it wins "
            "whatever the selectors. Takes effect within five minutes, without a deploy."
        ),
    )

    class Meta:
        verbose_name = "Site Settings"
        verbose_name_plural = "Site Settings"

    def __str__(self):
        return "Site Settings"

    # noinspection PyAttributeOutsideInit
    def save(self, *args, **kwargs):
        # Enforce singleton: always use pk=1
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def get_homepage_route(self):
        from apps.cms.models import CMSPage

        if self.homepage_page_id:
            selected_page = CMSPage.objects.filter(pk=self.homepage_page_id, status="published").first()
            if selected_page:
                return selected_page.route

        root_page = CMSPage.objects.filter(route="/", status="published").first()
        if root_page:
            return root_page.route

        return "/"
