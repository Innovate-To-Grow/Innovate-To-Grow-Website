"""Every argument a tool's handler or preview reads is declared in the tool's published input schema (R2-F-01), and
every declared argument is read.

The runner refuses an argument the schema does not declare, so a key a handler reads but the schema leaves out could
never arrive: the AI could not use that option at all. A declared argument nothing reads would be accepted and
ignored. ``tests.helpers.key_reader`` reads the source of each handler and preview (and of the ``apps`` helpers they
hand the call's arguments to) and collects the keys looked up there. What it cannot resolve is left out, so the first
check can miss a key but never reports one that is not read.
"""

import functools

from django.test import SimpleTestCase

from apps.mcp_server.services.tools import all_tools
from apps.mcp_server.tests.helpers.key_reader import handler_keys, tool_keys

# A planted handler that reads one key in each way the reader follows (``test_the_reader_follows_...``).
SHARED = ("from_global", "also_global")
shadowed = "never_read"


def check_fields(arguments, fields):
    return set(arguments) == set(fields)


def _helper(arguments, key, default="from_default"):
    return arguments.get(key), arguments[default]


def _planted(ctx, arguments):
    shadowed = str(ctx)  # a local name hides the module-level text of the same name
    for key in ("from_loop",):
        arguments.setdefault(key, None)
    found = [arguments[name] for name in SHARED if name in arguments]
    check_fields(arguments, {"from_check"})
    _helper(arguments, "from_call")
    return found, arguments.get(shadowed), arguments["direct"], arguments.pop("popped", None), "tested" in arguments


def _for_channel(channel, ctx, arguments):
    return arguments["after_partial"]


@functools.wraps(_planted)
def _wrapped(ctx, arguments):
    return arguments.get("in_wrapper"), _planted(ctx, arguments)


class HandlerKeyTests(SimpleTestCase):
    def test_every_key_a_handler_or_preview_reads_is_declared(self):
        undeclared = {tool.name: sorted(tool_keys(tool) - set(tool.schema()["properties"])) for tool in all_tools()}

        self.assertEqual({name: keys for name, keys in undeclared.items() if keys}, {})

    def test_every_declared_argument_is_read(self):
        """The other way round: an argument the schema offers but nothing reads would be accepted and ignored."""
        unread = {tool.name: sorted(set(tool.schema()["properties"]) - tool_keys(tool)) for tool in all_tools()}

        self.assertEqual({name: keys for name, keys in unread.items() if keys}, {})

    def test_the_reader_follows_helpers_loops_constants_partials_and_wrappers(self):
        planted = {"from_loop", "from_global", "also_global", "from_check", "from_call", "from_default", "direct"}

        self.assertEqual(handler_keys(_planted), planted | {"popped", "tested"})
        self.assertEqual(handler_keys(functools.partial(_for_channel, "email")), {"after_partial"})
        self.assertEqual(handler_keys(_wrapped), handler_keys(_planted) | {"in_wrapper"})
