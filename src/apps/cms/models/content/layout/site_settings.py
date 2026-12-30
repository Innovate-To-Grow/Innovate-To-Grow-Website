import copy

from django.core.validators import URLValidator
from django.db import models

from apps.cms.models.media import image_assets

# The default design tokens (see ``default_design_tokens``).
_DEFAULT_DESIGN_TOKENS = {
    "colors": {
        "primary": "#0f2d52",
        "primary_hover": "#005487",
        "secondary": "#005487",
        "text": "#323336",
        "text_dark": "#333333",
        "text_secondary": "#555555",
        "bg_light": "#f2f2f2",
        "bg_panel": "#f7f7f7",
        "bg_page": "#ffffff",
        # The odd rows of striped tables (.itg-table, the project lists): text #323336 on it is 12:1.
        "row_stripe": "#f9f9f9",
        "white": "#fff",
        "border": "#dddddd",
        "border_table": "#cccccc",
        "border_input": "#cccccc",
        # The edge of the search and filter fields (.itg-input, .itg-select): 3:1 on their grey fill.
        "border_field": "#858585",
        "accent_gold": "#dbaa00",
        "accent_gold_hover": "#be882c",
        "accent_bright": "#ffbf3c",
        "accent_menu": "#f8bd38",
        "sidebar_rule": "#0f5479",
        "footer_bar": "#142d52",
        "footer_bar_rule": "#d9a928",
        "highlight": "#fff6db",
        "tag_new": "#ffe9a8",
        # The fill of the ADDED / SAVED tag (.itg-tag-saved): its success-green text is 4.69:1 on it.
        "tag_added": "#e8f3eb",
        # The fill of the CURRENT tag (.itg-tag-current) on current-catalog rows: primary text is 11.5:1 on it.
        "tag_current": "#e1ecf3",
        "success": "#1e7b34",
        "disabled_text": "#6b6b6b",
        "disabled_bg": "#efefef",
        "disabled_border": "#d6d6d6",
        "footer_bg": "#e5e5e5",
        "error": "#9b1c1c",
        "error_light": "#b30000",
    },
    "typography": {
        "font_family_body": "'Open Sans', 'Segoe UI', Arial, sans-serif",
        "font_family_display": "'Khula', 'Open Sans', 'Segoe UI', Arial, sans-serif",
        "font_size_hero": "3rem",
        "font_size_h1": "2.25rem",
        "font_size_h2": "1.75rem",
        "font_size_h3": "1.5rem",
        "font_size_h4": "1.25rem",
        "font_size_lead": "1.125rem",
        "font_size_subtitle": "1.125rem",
        "font_size_body": "1rem",
        "font_size_meta": "1rem",
        "font_size_small": "0.875rem",
        "font_size_label": "1rem",
        "line_height_body": "1.5",
        "line_height_meta": "1.5",
        "line_height_heading": "1.5",
        "line_height_card": "1.4",
        "line_height_summary": "1.5",
    },
    "typography_mobile": {
        "font_size_hero_mobile": "2rem",
        "font_size_h1_mobile": "2.25rem",
        "font_size_h2_mobile": "1.75rem",
        "font_size_h3_mobile": "1.5rem",
        "font_size_h4_mobile": "1.25rem",
        "font_size_lead_mobile": "1.125rem",
        "font_size_table_mobile": "0.875rem",
    },
    "layout": {
        "page_max_width": "1170px",
        "page_narrow_width": "870px",
        "page_gutter": "1.5rem",
        "page_gutter_mobile": "1.25rem",
        "page_padding": "1rem 1.5rem 3rem",
        "page_padding_mobile": "1rem 1.25rem 2.5rem",
        "sidebar_width": "270px",
        "section_gap": "2rem",
        "list_indent": "1.5625rem",
        "prose_max_width": "none",
    },
    "borders": {
        "radius_card": "0",
        "radius_button": "0",
        "radius_image": "0",
        "radius_input": "4px",
    },
    "effects": {
        "transition_fast": "0.2s",
        "transition_link": "0.15s",
        "shadow_card_hover": "0 2px 8px rgba(15, 45, 82, 0.12)",
        "shadow_header": "0 6px 6px -2px rgba(121, 121, 121, 0.67)",
    },
}


def default_design_tokens():
    """Default design tokens: UC Merced School of Engineering subsite style.

    Values match the UC Merced Drupal subsite theme the original site used
    (innovatetogrow.ucmerced.edu): navy #0f2d52, header gold #dbaa00, menu gold
    #f8bd38, link hover / secondary blue #005487, sidebar rule #0f5479, footer
    bar #142d52 with a #d9a928 rule. Fonts are Open Sans for text and Khula for
    the site name, both loaded from Google Fonts in pages/index.html.
    """
    return copy.deepcopy(_DEFAULT_DESIGN_TOKENS)


class SiteSettings(models.Model):
    """Singleton model for site-wide settings like homepage selection.

    This intentionally extends plain models.Model instead of ProjectControlModel.
    The pk=1 singleton pattern (enforced in save()) is incompatible with UUID
    primary keys, soft-delete, and versioning provided by ProjectControlModel.
    A single-row settings table does not need those features.
    """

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
