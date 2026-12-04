"""``lock_cms_page_write`` refuses to proceed when the page or its route mappings moved underneath it."""

from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.models import CMSPage, RouteRedirect
from apps.cms.services.routing import route_write_locks
from apps.cms.services.routing.route_write_locks import (
    _lock_destination_pages,
    _lock_related_redirects,
    _related_redirect_route_values,
    lock_cms_page_write,
)


class PageWriteLockGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage.objects.create(slug="guide", route="/guide", title="Guide", status="published")

    def test_snapshot_lists_locked_routes_and_related_redirects(self):
        redirect = RouteRedirect.objects.create(source_path="/old-guide", destination_path="/guide")
        with lock_cms_page_write(self.page, candidate_route="/new-guide") as snapshot:
            self.assertEqual(snapshot.persisted_route, "/guide")
            self.assertEqual(snapshot.locked_routes, ("/guide", "/new-guide", "/old-guide"))
            self.assertEqual(snapshot.redirect_ids, (redirect.pk,))

    def test_new_page_has_no_persisted_route(self):
        page = CMSPage(slug="draft", route="/draft", title="Draft")
        with lock_cms_page_write(page) as snapshot:
            self.assertIsNone(snapshot.persisted_route)
            self.assertEqual(snapshot.locked_routes, ("/draft",))

    def test_mapping_added_between_reads_is_refused(self):
        late = [(None, "/guide", "/elsewhere")]
        with (
            patch.object(route_write_locks, "_related_redirect_route_values", side_effect=[[], late]),
            self.assertRaisesMessage(ValidationError, "Route mappings changed concurrently"),
            lock_cms_page_write(self.page),
        ):
            self.fail("the body must not run")

    def test_route_renamed_concurrently_is_refused(self):
        moved = CMSPage(pk=self.page.pk, route="/moved")
        with (
            patch.object(route_write_locks, "_lock_cms_page_instance", return_value=moved),
            self.assertRaisesMessage(ValidationError, "CMS page route changed concurrently"),
            lock_cms_page_write(self.page),
        ):
            self.fail("the body must not run")

    def test_page_deleted_before_the_write_is_refused(self):
        CMSPage.objects.filter(pk=self.page.pk).delete()
        with (
            self.assertRaisesMessage(ValidationError, "CMS page was deleted concurrently"),
            lock_cms_page_write(self.page),
        ):
            self.fail("the body must not run")


class LockHelperEmptyInputTests(TestCase):
    def test_empty_inputs_take_no_locks_and_run_no_queries(self):
        with self.assertNumQueries(0):
            self.assertEqual(_lock_destination_pages(["", None]), ())
            self.assertEqual(_lock_related_redirects(), ())
            self.assertEqual(_related_redirect_route_values([None]), [])
