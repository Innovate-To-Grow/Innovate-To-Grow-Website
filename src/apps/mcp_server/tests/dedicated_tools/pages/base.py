"""Independent Full, Read and edit, and Read-only grants for end-to-end page tests."""

import json

from apps.cms.models import CMSPage, Sponsor, SponsorYear
from apps.mcp_server.models import McpConnection
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token


def client_for(owner, access):
    return McpTestClient(make_token(make_connection(owner, access_level=access)))


def sponsor_pair():
    sponsors = [Sponsor.objects.create(name=name) for name in ("Keep", "Source")]
    for sponsor in sponsors:
        SponsorYear.objects.create(sponsor=sponsor, year=2026)
    target, source = [str(s.pk) for s in sponsors]
    return target, source, {"operation": "sponsor.merge", "parameters": {"pks": [target, source], "target": target}}


class PageCallsMixin:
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

    def check_wall(self, page, sponsor_id):
        wall = next(b for b in self.read(page)["blocks"] if b["block_type"] == "sponsor_custom_wall")
        self.assertEqual(wall["data"]["sponsor_ids"], [sponsor_id])
        self.assertEqual(page.blocks.get(block_type="sponsor_custom_wall").data["sponsor_ids"], [sponsor_id])

    def all_blocks(self, page):
        offset, parts, versions = 0, [], set()
        while offset is not None:
            result = self.read(page, blocks_as_json=True, offset=offset)
            self.assertEqual(result["offset"], offset)
            parts.append(result["chunk"])
            versions.add((result["updated_at"], result["length"]))
            if result["next_offset"] is not None:
                self.assertGreater(result["next_offset"], offset)
                self.assertEqual(result["next_offset"], offset + len(result["chunk"]))
            offset = result["next_offset"]
        self.assertEqual(len(versions), 1)
        joined = "".join(parts)
        self.assertEqual(len(joined), result["length"])
        return json.loads(joined)


class PageClientsMixin(PageCallsMixin):
    def setUp(self):
        super().setUp()
        self.admin = make_admin("reviewer@example.org")
        self.full = client_for(self.admin, McpConnection.AccessLevel.FULL)
        self.writer = client_for(make_admin("editor@example.org"), McpConnection.AccessLevel.WRITE)
        self.reader = client_for(make_admin("reader@example.org"), McpConnection.AccessLevel.READ)
