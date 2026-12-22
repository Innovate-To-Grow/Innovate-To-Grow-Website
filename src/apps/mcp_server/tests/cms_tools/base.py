"""Shared set-up for the CMS tool tests: an Admin's full-access connection, its MCP client, page factories and a
call an Admin approved."""

from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.test import TestCase

from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage
from apps.mcp_server.models import McpCallLog, McpChange

from ..helpers import McpTestClient, decide, make_admin, make_connection, make_token


def rich_text(body: str, **extra) -> dict:
    return {"block_type": "rich_text", "data": {"body_html": f"<p>{body}</p>"}, **extra}


def make_page(slug="about", *, status="published", bodies=("A", "B", "C"), **fields) -> CMSPage:
    page = CMSPage.objects.create(slug=slug, route=f"/{slug}", title=slug.title(), status=status, **fields)
    for index, body in enumerate(bodies):
        CMSBlock.objects.create(
            page=page, block_type="rich_text", sort_order=index, data={"body_html": f"<p>{body}</p>"}
        )
    return page


def make_blocks_widget(page, *, sort_orders=(0,), slug="partners-widget") -> CMSEmbedWidget:
    widget = CMSEmbedWidget(widget_type="blocks", page=page, slug=slug, block_sort_orders=list(sort_orders))
    widget.full_clean()
    widget.save()
    return widget


class CmsToolTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.connection = make_connection(self.admin)
        self.mcp = McpTestClient(make_token(self.connection))

    def call(self, tool, **arguments):
        data, is_error = self.mcp.call_json(tool, self.versioned(tool, arguments))
        self.assertFalse(is_error, data)
        return data

    def call_error(self, tool, **arguments) -> str:
        data, is_error = self.mcp.call_json(tool, self.versioned(tool, arguments))
        self.assertTrue(is_error, data)
        return data

    @staticmethod
    def versioned(tool, arguments) -> dict:
        """cms_replace_blocks needs the version of the page its list was built from (R2-F-02). A test that is not
        about that sends the page's current one, as a client does right after cms_get_page; a test that is passes
        ``expected_updated_at`` itself, or calls ``self.mcp`` directly to send none."""
        if tool != "cms_replace_blocks" or "expected_updated_at" in arguments:
            return arguments
        page = CMSPage.objects.filter(slug=arguments.get("slug")).first()
        return {**arguments, "expected_updated_at": page.updated_at.isoformat()} if page else arguments

    def approved(self, tool, **arguments):
        """Request, let an Admin approve, then make the same call; returns its result."""
        decide(self.call(tool, **arguments), self.admin)
        return self.call(tool, **arguments)

    @staticmethod
    def bodies(page) -> list[str]:
        return [block.data["body_html"] for block in page.blocks.order_by("sort_order")]

    @staticmethod
    def block_ids(page) -> list[str]:
        return [str(pk) for pk in page.blocks.order_by("sort_order").values_list("pk", flat=True)]

    def last_change(self) -> McpChange:
        return McpChange.objects.latest("created_at")

    def last_call(self) -> McpCallLog:
        return McpCallLog.objects.latest("created_at")

    def last_log_entry(self, page) -> LogEntry:
        return LogEntry.objects.filter(object_id=str(page.pk)).latest("action_time")

    @staticmethod
    def models_in(snapshot) -> list[str]:
        return [record["model"] for record in snapshot]
