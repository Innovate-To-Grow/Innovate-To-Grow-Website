"""Replace the "Sponsor Year" block (a hand-typed list) with the "Customized Sponsor Wall" block (picked sponsors).

Each sponsor_year block becomes a sponsor_custom_wall block titled "<year> Sponsors" that picks the sponsors whose
name or spelling matches the typed names. When a typed name matches no sponsor (or the list is empty), a numeric year
also picks that whole year, so the block shows at least that year's sponsors rather than silently losing a name.
Unmatched names are printed for staff to add under CMS > Sponsors.
"""

import re
import unicodedata

from django.core.cache import cache
from django.db import migrations, models

_WORD_RE = re.compile(r"\w+")


def _normalize(name):
    # A frozen copy of apps.cms.models.content.sponsors.names.normalize_organization_name: the migration must keep
    # matching the same way if that function changes later.
    text = unicodedata.normalize("NFKC", str(name or "")).casefold().replace("&", " and ")
    return " ".join(_WORD_RE.findall(text))[:255].strip()


def _sponsor_ids_by_key(apps):
    Sponsor = apps.get_model("cms", "Sponsor")
    SponsorAlias = apps.get_model("cms", "SponsorAlias")
    by_key = {}
    for sponsor_id, name in Sponsor.objects.values_list("id", "name"):
        by_key.setdefault(_normalize(name), str(sponsor_id))
    # A spelling is unique and says which sponsor a sheet name means, so it wins over a display name.
    for sponsor_id, key in SponsorAlias.objects.values_list("sponsor_id", "normalized_name"):
        by_key[key] = str(sponsor_id)
    return by_key


def _clear_page_caches(blocks):
    # Historical models send no signals, so the CMSBlock cache invalidation does not run here.
    cache.delete("cms:homepage")
    for route in {block.page.route for block in blocks}:
        cache.delete(f"cms:page:{route}")


def convert_sponsor_year_blocks(apps, schema_editor):
    CMSBlock = apps.get_model("cms", "CMSBlock")
    blocks = list(CMSBlock.objects.filter(block_type="sponsor_year").select_related("page"))
    if not blocks:
        return
    by_key = _sponsor_ids_by_key(apps)
    for block in blocks:
        data = block.data if isinstance(block.data, dict) else {}
        year = str(data.get("year", "")).strip()
        sponsor_ids = []
        unmatched = []
        for sponsor in data.get("sponsors") or []:
            if not isinstance(sponsor, dict):
                continue
            sponsor_id = by_key.get(_normalize(sponsor.get("name")))
            if sponsor_id is None:
                unmatched.append(str(sponsor.get("name") or "").strip())
            elif sponsor_id not in sponsor_ids:
                sponsor_ids.append(sponsor_id)
        years = []
        if (unmatched or not sponsor_ids) and year.isdigit() and 1990 <= int(year) <= 2100:
            years = [int(year)]
        if unmatched:
            print(f"\n  {block.page.route}: sponsors not found under CMS > Sponsors: {', '.join(unmatched)}")
        block.block_type = "sponsor_custom_wall"
        block.data = {
            "heading": f"{year} Sponsors" if year else "",
            "show_without_logo": True,
            "years": years,
            "sponsor_ids": sponsor_ids,
        }
        block.save(update_fields=["block_type", "data", "updated_at"])
    _clear_page_caches(blocks)


def restore_sponsor_year_blocks(apps, schema_editor):
    """Back to typed lists: the picked sponsors (and those of picked years) as they are now, A-Z."""
    CMSBlock = apps.get_model("cms", "CMSBlock")
    Sponsor = apps.get_model("cms", "Sponsor")
    blocks = list(CMSBlock.objects.filter(block_type="sponsor_custom_wall").select_related("page"))
    for block in blocks:
        data = block.data if isinstance(block.data, dict) else {}
        heading = str(data.get("heading") or "").strip()
        years = [year for year in data.get("years") or [] if isinstance(year, int)]
        ids = [item for item in data.get("sponsor_ids") or [] if isinstance(item, str)]
        picked = Sponsor.objects.filter(models.Q(pk__in=ids) | models.Q(years__year__in=years)).distinct()
        sponsors = [
            {
                "name": sponsor.name,
                "logo_url": sponsor.logo.file.url if sponsor.logo_id and sponsor.logo.file else "",
                "website": sponsor.website,
            }
            for sponsor in picked.select_related("logo").order_by("name")
        ]
        block.block_type = "sponsor_year"
        block.data = {"year": re.sub(r"\s*Sponsors$", "", heading) or "Sponsors", "sponsors": sponsors}
        block.save(update_fields=["block_type", "data", "updated_at"])
    _clear_page_caches(blocks)


BLOCK_TYPE_CHOICES = [
    ("hero", "Hero Banner"),
    ("rich_text", "Rich Text"),
    ("faq_list", "FAQ List"),
    ("link_list", "Link List"),
    ("cta_group", "CTA Buttons"),
    ("image_text", "Image + Text"),
    ("notice", "Notice / Callout"),
    ("contact_info", "Contact Info"),
    ("section_group", "Section Group"),
    ("table", "Data Table"),
    ("numbered_list", "Numbered List"),
    ("proposal_cards", "Proposal Cards"),
    ("navigation_grid", "Navigation Grid"),
    ("sponsor_wall", "Sponsor Wall (all years)"),
    ("sponsor_custom_wall", "Customized Sponsor Wall"),
    ("embed", "Embed (iframe)"),
    ("embed_widget", "Embed CMS Widget"),
]


class Migration(migrations.Migration):
    dependencies = [
        ("cms", "0035_sponsor_wall"),
    ]

    operations = [
        migrations.AlterField(
            model_name="cmsblock",
            name="block_type",
            field=models.CharField(choices=BLOCK_TYPE_CHOICES, max_length=30),
        ),
        migrations.RunPython(convert_sponsor_year_blocks, restore_sponsor_year_blocks),
    ]
