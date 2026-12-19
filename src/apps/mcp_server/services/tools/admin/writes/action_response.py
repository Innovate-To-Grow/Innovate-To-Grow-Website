"""Reading what an admin action returned, the way the changelist view would treat it.

Actions were written for a browser: most return nothing (stay on the changelist) or a redirect, some stream a file,
and some render an intermediate page (a form asking for more input, an "are you sure" step). The last kind cannot
be completed over MCP, so the call fails and its transaction rolls back whatever the action already did.
"""

from django.http import FileResponse, HttpResponseBase, StreamingHttpResponse

from ...core import ToolError

FILE_NOTE = "The action produced a file download; files are not delivered over MCP. Download it in I2G Admin."


def interpret(response) -> str | None:
    """``None`` when the action finished, a note when it produced a file; ToolError for an intermediate page."""
    if response is None or not isinstance(response, HttpResponseBase):
        return None
    if 300 <= response.status_code < 400:
        return None
    if isinstance(response, FileResponse | StreamingHttpResponse) or "attachment" in response.get(
        "Content-Disposition", ""
    ):
        return FILE_NOTE
    raise ToolError("This action needs its own page in I2G Admin (it asks for more input); run it there.")
