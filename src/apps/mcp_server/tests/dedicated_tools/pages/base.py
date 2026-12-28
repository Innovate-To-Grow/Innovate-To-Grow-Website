"""Independent Full, Read and edit, and Read-only grants for end-to-end page tests."""

import json

from apps.cms.models import CMSPage
from apps.mcp_server.models import McpConnection
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token


def client_for(owner, access):
    return McpTestClient(make_token(make_connection(owner, access_level=access)))


class PageClientsMixin:
    def setUp(self):
        super().setUp()
        self.admin = make_admin("reviewer@example.org")
        self.full = client_for(self.admin, McpConnection.AccessLevel.FULL)
        self.writer = client_for(make_admin("editor@example.org"), McpConnection.AccessLevel.WRITE)
        self.reader = client_for(make_admin("reader@example.org"), McpConnection.AccessLevel.READ)

    def ok(self, client, name, **params):
        result, error = client.call_json(name, params)
        self.assertFalse(error, result)
        return result

    def draft(self, slug, block_type, data, **fields):
        result = self.ok(
            self.writer,
            "cms_create_page",
            slug=slug,
            route="/" + slug,
            title=slug,
            blocks=[{"block_type": block_type, "data": data}],
            **fields,
        )
        return CMSPage.objects.get(pk=result["page"]["id"]), result

    def read(self, page, **kwargs):
        return self.ok(self.reader, "cms_get_page", slug=page.slug, **kwargs)

    def all_blocks(self, page):
        offset, parts, versions = 0, [], set()
        while offset is not None:
            result = self.read(page, blocks_as_json=True, offset=offset)
            parts.append(result["chunk"])
            versions.add(result["updated_at"])
            if result["next_offset"] is not None:
                self.assertGreater(result["next_offset"], offset)
            offset = result["next_offset"]
        self.assertEqual(len(versions), 1)
        return json.loads("".join(parts))
