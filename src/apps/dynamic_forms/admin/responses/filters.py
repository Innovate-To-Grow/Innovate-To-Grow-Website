"""Filters of the responses list: form (only forms the user may read), status (submitted by default; drafts are
private progress and hidden unless asked for), submitted date range (site time zone), source, verification state,
attachments. Every choice list is built from the rows the user may already see."""

from datetime import datetime, time, timedelta

from django.contrib import admin
from django.utils import timezone
from unfold.contrib.filters.admin import RangeDateFilter
from unfold.utils import parse_date_str

from ...access import forms_with_capability
from ...constants import ResponseStatus, SourceKind
from ...services.answers import snapshot_upload_ids
from .columns import contact_counts

SOURCE_LIMIT = 30


class PermittedFormFilter(admin.RelatedFieldListFilter):
    """``?form__id__exact=<uuid>`` (the link the form's pages use), listing only forms with ``view_responses``.
    Always applied, even with a single choice (Django would otherwise ignore the parameter)."""

    def has_output(self):
        return True

    def field_choices(self, field, request, model_admin):
        forms = forms_with_capability(request.user, "view_responses").order_by("title")
        return [(form.pk, str(form)) for form in forms]


class StatusFilter(admin.SimpleListFilter):
    title = "status"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return ((ResponseStatus.SUBMITTED, "Submitted"), (ResponseStatus.DRAFT, "Drafts in progress"))

    def choices(self, changelist):
        current = self.value() or ResponseStatus.SUBMITTED
        for value, label in self.lookup_choices:
            yield {
                "selected": current == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        status = ResponseStatus.DRAFT if self.value() == ResponseStatus.DRAFT else ResponseStatus.SUBMITTED
        return queryset.filter(status=status)


class SubmittedDateFilter(RangeDateFilter):
    """Submitted between two dates (inclusive), as days in the site time zone."""

    def queryset(self, request, queryset):
        zone = timezone.get_current_timezone()
        start = parse_date_str(self.used_parameters.get(f"{self.parameter_name}_from") or "")
        end = parse_date_str(self.used_parameters.get(f"{self.parameter_name}_to") or "")
        if start:
            queryset = queryset.filter(submitted_at__gte=timezone.make_aware(datetime.combine(start, time.min), zone))
        if end:
            limit = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), zone)
            queryset = queryset.filter(submitted_at__lt=limit)
        return queryset


class SourceFilter(admin.SimpleListFilter):
    title = "source"
    parameter_name = "source"
    STANDALONE = "standalone"
    DELETED = "deleted_page"

    def lookups(self, request, model_admin):
        rows = (
            model_admin.get_queryset(request)
            .filter(source_kind=SourceKind.PAGE)
            .exclude(source_route="")
            .values_list("source_route", flat=True)
            .distinct()
            .order_by("source_route")[:SOURCE_LIMIT]
        )
        choices = [(self.STANDALONE, "Standalone page"), (self.DELETED, "Deleted pages")]
        return choices + [(route, route) for route in rows]

    def queryset(self, request, queryset):
        value = self.value()
        if not value:
            return queryset
        if value == self.STANDALONE:
            return queryset.filter(source_kind=SourceKind.STANDALONE)
        if value == self.DELETED:
            return queryset.filter(source_kind=SourceKind.PAGE, source_page__isnull=True)
        return queryset.filter(source_kind=SourceKind.PAGE, source_route=value)


class VerificationFilter(admin.SimpleListFilter):
    """Email and phone answers as submitted: every supplied contact verified, some not verified, or none supplied."""

    title = "verification"
    parameter_name = "verification"

    def lookups(self, request, model_admin):
        return (
            ("verified", "All contacts verified"),
            ("unverified", "Has an unverified contact"),
            ("none", "No email or phone answer"),
        )

    def queryset(self, request, queryset):
        value = self.value()
        if value not in ("verified", "unverified", "none"):
            return queryset
        keep = []
        for pk, answers in queryset.values_list("pk", "answers").iterator():
            verified, unverified = contact_counts(answers)
            state = "unverified" if unverified else ("verified" if verified else "none")
            if state == value:
                keep.append(pk)
        return queryset.filter(pk__in=keep)


class AttachmentsFilter(admin.SimpleListFilter):
    title = "attachments"
    parameter_name = "attachments"

    def lookups(self, request, model_admin):
        return (("yes", "With attachments"), ("no", "Without attachments"))

    def queryset(self, request, queryset):
        """Files of the current answers only: a response whose files were all replaced away keeps none."""
        if self.value() not in ("yes", "no"):
            return queryset
        with_files = [
            pk for pk, answers in queryset.values_list("pk", "answers").iterator() if snapshot_upload_ids(answers)
        ]
        if self.value() == "yes":
            return queryset.filter(pk__in=with_files)
        return queryset.exclude(pk__in=with_files)
