"""The per-client setup steps on "Connect an AI client". Every client signs in with OAuth: the staff member pastes
the MCP URL, signs in to I2G Admin and approves; nobody creates or copies a secret. ``{url}`` is the MCP URL."""

SERVER_NAME = "i2g-admin"

CLIENTS = [
    {
        "key": "claude",
        "title": "Claude.ai (web, desktop and mobile)",
        "steps": [
            "Open Settings (Customize) → Connectors → Add custom connector.",
            'Name it "I2G Admin" and paste the MCP URL: {url}',
            "Click Add, then Connect. Sign in to I2G Admin and approve.",
        ],
        "notes": [
            "Team and Enterprise plans: an owner first adds the connector under Organization settings → Connectors; "
            "then each member opens it and clicks Connect, so every member acts as themselves.",
        ],
        "snippets": [],
    },
    {
        "key": "chatgpt",
        "title": "ChatGPT (web)",
        "steps": [
            "Open Plugins → + → Add custom MCP server.",
            'Name: "I2G Admin". URL: {url}. Authentication: OAuth.',
            "Click Create, then sign in to I2G Admin and approve.",
        ],
        "notes": [
            "On Business, Enterprise and Edu workspaces an admin may have to allow custom MCP servers (developer mode) "
            "before members can add one.",
            "Use a regular chat for writes. If tools are missing, ask a workspace admin to check tool access and "
            "refresh the published tool list. Deep research supports reads only.",
        ],
        "snippets": [],
    },
    {
        "key": "codex",
        "title": "ChatGPT desktop / Codex app",
        "steps": [
            'Open Settings → MCP servers → Add server. Name: "{name}". Type: Streamable HTTP. URL: {url}.',
            "Click Save, then Authenticate: sign in to I2G Admin and approve.",
        ],
        "notes": ["Or from a terminal (Codex CLI), or in ~/.codex/config.toml:"],
        "snippets": [
            {"label": "Codex CLI", "text": "codex mcp add {name} --url {url}\ncodex mcp login {name}"},
            {"label": "~/.codex/config.toml", "text": '[mcp_servers.{name}]\nurl = "{url}"'},
        ],
    },
    {
        "key": "claude-code",
        "title": "Claude Code",
        "steps": [
            "Run the command below, then type /mcp in Claude Code and choose Authenticate (or run claude mcp login "
            "{name}). Sign in to I2G Admin and approve.",
        ],
        "notes": ["To share it with a project, add it to the project's .mcp.json instead:"],
        "snippets": [
            {"label": "Terminal", "text": "claude mcp add --transport http {name} {url}"},
            {"label": ".mcp.json", "text": '{{"mcpServers": {{"{name}": {{"type": "http", "url": "{url}"}}}}}}'},
        ],
    },
    {
        "key": "generic",
        "title": "Any other MCP client",
        "steps": [
            "Add a remote (Streamable HTTP) MCP server with the URL {url} and OAuth sign-in; leave client ID and "
            "secret empty. Sign in to I2G Admin and approve when the client opens the browser.",
        ],
        "notes": [],
        "snippets": [{"label": "JSON config", "text": '{{"mcpServers": {{"{name}": {{"url": "{url}"}}}}}}'}],
    },
]


def clients_for(url: str) -> list[dict]:
    """``CLIENTS`` with the MCP URL and server name filled in."""
    values = {"url": url, "name": SERVER_NAME}
    filled = []
    for client in CLIENTS:
        filled.append(
            {
                **client,
                "steps": [step.format(**values) for step in client["steps"]],
                "notes": [note.format(**values) for note in client["notes"]],
                "snippets": [
                    {"label": snippet["label"], "text": snippet["text"].format(**values)}
                    for snippet in client["snippets"]
                ],
            }
        )
    return filled
