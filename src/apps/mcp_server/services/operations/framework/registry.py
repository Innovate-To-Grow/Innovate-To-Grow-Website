"""Declare adapter input, authority and effects together. An adapter prepares a plan, never executes on preview."""

from collections.abc import Callable
from dataclasses import dataclass

from django.apps import apps
from jsonschema import Draft202012Validator

from ...tools.admin.bridge.lookup import load_object
from ...tools.core import FULL, READ, PermissionDeniedError, ToolError
from ...tools.core.admin_request import build_admin_request, model_admin_for, require_permission

TEXT = {"type": "string", "minLength": 1}
PK = {"type": "string", "minLength": 1, "maxLength": 255}
PKS = {"type": "array", "minItems": 1, "maxItems": 100, "uniqueItems": True, "items": PK}
FLAG = {"type": "boolean"}
TICKET_REPLAY_OPERATIONS = frozenset({"tickets.send", "tickets.create_and_send", "tickets.save_and_send"})
VALUES = {"type": "object", "minProperties": 1}
FILE = {
    "type": "object",
    "properties": {"filename": TEXT, "content_base64": TEXT},
    "required": ["filename", "content_base64"],
    "additionalProperties": False,
}
REPLAYABLE_MEMBER_WRITES = frozenset(
    {
        "authn.ContactEmail.add",
        "authn.ContactEmail.change",
        "authn.ContactEmail.delete_selected",
        "authn.ContactEmail.list_edit",
        "authn.ContactEmail.make_primary",
        "authn.ContactEmail.mark_unverified",
        "authn.ContactEmail.mark_verified",
        "authn.ContactEmail.toggle_subscribe",
        "authn.ContactPhone.add",
        "authn.ContactPhone.change",
        "authn.ContactPhone.delete_selected",
        "authn.ContactPhone.list_edit",
        "authn.ContactPhone.mark_unverified",
        "member.access",
        "member.add_with_contacts",
        "member.contacts",
        "member.normalize_phones",
        "member.switch_primary",
    }
)


REPLAYABLE_SHEET_WRITES = frozenset(
    {
        "authn.MemberSheetSyncConfig.add",
        "authn.MemberSheetSyncConfig.change",
        "authn.MemberSheetSyncConfig.delete_selected",
        "projects.PastProjectsSheetConfig.add",
        "projects.PastProjectsSheetConfig.change",
        "past_projects.auto_sync",
    }
)


@dataclass(frozen=True)
class Plan:
    preview: dict
    commit: Callable[[], dict] | None = None
    download: Callable | None = None


@dataclass(frozen=True)
class Invocation:
    ctx: object
    ma: object
    request: object
    obj: object
    params: dict
    name: str


@dataclass(frozen=True)
class Operation:
    name: str
    title: str
    model: str
    permission: str
    schema: dict
    prepare: Callable[[Invocation], Plan]
    access: str
    opt_ins: tuple
    routes: tuple
    actions: tuple
    authorize: Callable | None

    @property
    def finish_in_admin(self):
        """These signed-in actions can be proposed over MCP but only submitted in the owner's browser."""
        from ...tools.admin.bridge.exposure import READ_ONLY_CONFIG_LABELS

        if (
            self.access == READ
            or self.name.endswith(".export")
            or self.name == "mail.SmsConfig.change"
            or self.name in REPLAYABLE_MEMBER_WRITES | REPLAYABLE_SHEET_WRITES
        ):
            return False
        return (
            self.model.lower() in READ_ONLY_CONFIG_LABELS
            or self.model in {"authn.ContactEmail", "authn.ContactPhone"}
            or self.name == "members.apply"
        )

    def allowed(self, connection):
        return connection.allows(FULL if self.opt_ins else self.access) and all(
            getattr(connection, key) for key in self.opt_ins
        )

    def admin(self, ctx):
        request = build_admin_request(ctx, method="GET" if self.access == READ else "POST")
        ma = model_admin_for(apps.get_model(self.model))
        require_permission(ma, request, self.permission)
        if self.actions and not self.routes and not set(self.actions).intersection(ma.get_actions(request)):
            # The changelist can restrict actions independently of model permissions, e.g. per-form grants.
            raise PermissionDeniedError(
                f"This admin action is not available to you. You cannot {self.permission} {ma.opts.verbose_name_plural} through this action."
            )
        return ma, request

    def check_target(self, ma, request, obj):
        """Run the same per-record policy during discovery, preview and execution."""
        require_permission(ma, request, "view", obj)
        require_permission(ma, request, self.permission, obj)
        if self.authorize:
            self.authorize(ma, request, obj)

    def plan(self, ctx, params):
        if not self.allowed(ctx.connection):
            raise PermissionDeniedError(
                f"Reconnect with full access and the required opt-ins: {', '.join(self.opt_ins) or 'none'}."
            )
        error = next(Draft202012Validator(self.schema).iter_errors(params), None)
        if error:
            raise ToolError(
                f"Invalid operation parameters at {error.json_path} ({error.validator}). Use describe_admin_capability."
            )
        ma, request = self.admin(ctx)
        obj = None
        if "pk" in params:
            obj = load_object(ma, request, params["pk"], permission=self.permission)
            if self.permission == "view" and self.access == FULL:
                ma.model._base_manager.select_for_update().filter(pk=obj.pk).exists()
                obj = load_object(ma, request, params["pk"])
            self.check_target(ma, request, obj)
            if self.access == FULL:
                ctx.bind_rows([obj])
        plan = self.prepare(Invocation(ctx, ma, request, obj, params, self.name))
        if (plan.commit is None) != (self.access == READ):
            raise ToolError("Incorrect operation access declaration.")
        return plan


OPERATIONS: dict[str, Operation] = {}


def register_operation(
    name,
    title,
    model,
    *,
    permission="change",
    fields=None,
    optional=(),
    read=False,
    opt_ins=(),
    routes=(),
    actions=(),
    authorize=None,
):
    """Register a named operation, supplying Django URL names and changelist action names for the coverage check."""
    fields = fields or {}
    schema = {
        "type": "object",
        "properties": fields,
        "additionalProperties": False,
        "required": sorted(set(fields) - set(optional)),
    }
    Draft202012Validator.check_schema(schema)

    def register(handler):
        if name in OPERATIONS:
            raise ValueError(f"Duplicate MCP operation {name}")
        OPERATIONS[name] = Operation(
            name,
            title,
            model,
            permission,
            schema,
            handler,
            READ if read else FULL,
            tuple(opt_ins),
            tuple(routes),
            tuple(actions),
            authorize,
        )
        return handler

    return register
