"""Member lookup tools: find members by name, email, phone or organization, and read one member's details.

Both go through ``MemberAdmin``: its view permission, its queryset and its search (every email address, names,
organization, title, a phone number typed in any format, exact email matches first), so the AI finds the same
members, in the same order, as an Admin typing the same words into the member list.
"""

import uuid

from apps.authn.models import Member

from ..core import READ, Tool, ToolError, register
from ..core.admin_request import build_admin_request, model_admin_for, require_permission
from .lookup import admin_role, serialize_member

MAX_RESULTS = 50
# Columns a lookup never needs: the multi-megabyte base64 image and the password hash.
DEFERRED = ("profile_image", "password")


def _member_admin(ctx):
    member_admin = model_admin_for(Member)
    request = build_admin_request(ctx, method="GET", path="/admin/authn/member/")
    require_permission(member_admin, request, "view")
    return member_admin, request


def _limit(value) -> int:
    try:
        return max(1, min(MAX_RESULTS, int(value)))
    except (TypeError, ValueError):
        return 20


def _member_id(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def find_members(ctx, arguments):
    query = str(arguments.get("query") or "").strip()
    if not query:
        raise ToolError("Give a query: a name, an email address (or part of one), a phone number or an organization.")
    member_admin, request = _member_admin(ctx)
    queryset = member_admin.get_queryset(request).defer(*DEFERRED)
    # The search always spans the email (and phone) rows, so a member can match more than once.
    queryset = member_admin.get_search_results(request, queryset, query)[0].distinct()
    limit = _limit(arguments.get("limit"))
    members = list(queryset[: limit + 1])
    for member in members[:limit]:
        require_permission(member_admin, request, "view", member)
    ctx.count_rows(min(len(members), limit))
    return {
        "members": [serialize_member(member) for member in members[:limit]],
        "more": len(members) > limit,
    }


def get_member(ctx, arguments):
    member_id = _member_id(arguments.get("member_id"))
    if member_id is None:
        raise ToolError("member_id must be a member's id (a UUID), e.g. from find_members.")
    member_admin, request = _member_admin(ctx)
    member = member_admin.get_queryset(request).defer(*DEFERRED).filter(pk=member_id).first()
    if member is None:
        raise ToolError("No member has that id.")
    require_permission(member_admin, request, "view", member)
    ctx.count_rows(1)
    data = serialize_member(member)
    data["admin_role"] = admin_role(member)
    data["last_login"] = member.last_login
    data["event_registrations"] = member.event_registrations.count()
    return data


register(
    Tool(
        name="find_members",
        title="Find members",
        description=(
            "Search members like the I2G Admin member list: every word must match a name, an email address, the "
            "organization or the title; a phone number in any format matches its digits; exact email matches come "
            "first. Returns each member's name, organization, title, whether the account is active, emails and "
            "phones (with verified / subscribed), and their I2G Admin URL. 'more' is true when more members match "
            "than limit."
        ),
        handler=find_members,
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS, "default": 20},
            },
            "required": ["query"],
        },
        access=READ,
    ),
    Tool(
        name="get_member",
        title="Read a member",
        description=(
            "One member's details by id: what find_members returns plus the effective Admin role, last sign-in and how many event "
            "registrations they have."
        ),
        handler=get_member,
        input_schema={"type": "object", "properties": {"member_id": {"type": "string"}}, "required": ["member_id"]},
        access=READ,
        single_record=True,
    ),
)
