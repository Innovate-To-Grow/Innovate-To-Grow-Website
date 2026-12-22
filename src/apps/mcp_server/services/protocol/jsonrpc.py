"""JSON-RPC 2.0 framing for the MCP endpoint."""

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
HEADER_MISMATCH = -32020
UNSUPPORTED_VERSION = -32022


class RpcError(Exception):
    def __init__(self, code: int, message: str, *, data=None, http_status: int = 200):
        super().__init__(message)
        self.code, self.message, self.data, self.http_status = code, message, data, http_status


def result(message_id, payload: dict) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "result": payload}


def error(message_id, code: int, message: str, data=None) -> dict:
    body = {"code": code, "message": message}
    if data is not None:
        body["data"] = data
    return {"jsonrpc": "2.0", "id": message_id, "error": body}


def validate(message) -> tuple[object, str, dict, bool]:
    """``(id, method, params, is_notification)`` of one JSON-RPC message, or ``RpcError``."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        raise RpcError(INVALID_REQUEST, "Expected one JSON-RPC 2.0 message object (batches are not supported).")
    method = message.get("method")
    if not isinstance(method, str) or not method:
        raise RpcError(INVALID_REQUEST, "The message has no method.")
    params = message.get("params") or {}
    if not isinstance(params, dict):
        raise RpcError(INVALID_PARAMS, "params must be an object.")
    return message.get("id"), method, params, "id" not in message
