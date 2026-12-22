"""Shared lookups for the custom campaign admin views (email and SMS)."""

from django.contrib.admin.utils import unquote
from django.core.exceptions import ValidationError
from django.http import Http404


def get_campaign_or_404(model, object_id):
    """The campaign for ``object_id``; a missing or malformed id is a 404, like Django's own admin views."""
    try:
        return model.objects.get(pk=unquote(str(object_id)))
    except (model.DoesNotExist, ValidationError, ValueError):
        raise Http404(f"{model._meta.verbose_name} not found.") from None


def confirmation_matches(typed, campaign_name):
    """Whether the typed confirmation equals the campaign name, ignoring runs of whitespace (HTML collapses them)."""
    return " ".join((typed or "").split()) == " ".join((campaign_name or "").split())
