"""The public MCP surface for approved workflows. See framework.registry for the adapter contract."""

from ...tools.admin.bridge.lookup import MODEL_PARAM
from ...tools.core import APPROVAL_NOTE, FULL, Tool, register
from ..framework import discovery, dispatch
from ..framework.registry import PK, TEXT
from .history import HISTORY

OPERATION = {"properties": {"operation": TEXT, "parameters": {"type": "object"}}, "required": ["operation"]}

register(
    HISTORY,
    Tool(
        "whoami",
        "Show current Admin and grant",
        "Check the connection, OAuth scope, server version and effective tools.",
        discovery.whoami,
    ),
    Tool(
        "list_admin_actions",
        "List available Admin actions",
        "List changelist actions, access requirements and execution paths for one registered model.",
        discovery.list_actions,
        {"properties": {"model": MODEL_PARAM}, "required": ["model"]},
    ),
    Tool(
        "describe_admin_action",
        "Describe an Admin action",
        "Show the tool or adapter and availability of a named Admin action.",
        discovery.describe_action,
        {"properties": {"model": MODEL_PARAM, "action": TEXT}, "required": ["model", "action"]},
    ),
    Tool(
        "list_admin_capabilities",
        "Discover Admin workflows",
        "List registered operations and protected workflows. Use app or query to filter Admin navigation by its display names, or model and pk for object permissions.",
        discovery.capabilities,
        {
            "properties": {
                "model": MODEL_PARAM,
                "pk": PK,
                "app": TEXT,
                "query": TEXT,
                "offset": {"type": "integer", "minimum": 0},
            }
        },
    ),
    Tool(
        "describe_admin_capability",
        "Describe an Admin workflow",
        "Get parameter schema, grant requirements and approval policy. Pass pk for an existing object's editable form.",
        discovery.describe,
        {"properties": {"operation": TEXT, "pk": PK}, "required": ["operation"]},
    ),
    Tool(
        "preview_admin_operation",
        "Inspect an Admin workflow",
        "Run a registered read or validate a write without saving or requesting approval. Use describe_admin_capability for parameters.",
        dispatch.preview,
        OPERATION,
        open_world=True,
    ),
    Tool(
        "execute_admin_operation",
        "Execute an approved Admin workflow",
        "Execute a named write with its exact parameters. Rechecks access, approval and data revision." + APPROVAL_NOTE,
        dispatch.execute,
        OPERATION,
        access=FULL,
        preview=dispatch.preview,
        open_world=True,
        approval_reason="This Admin operation may change data, contact external services or affect real users.",
    ),
)
