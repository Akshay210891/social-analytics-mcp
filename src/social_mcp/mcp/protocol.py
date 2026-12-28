"""JSON-RPC 2.0 Model Context Protocol (MCP) message dispatcher."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from social_mcp import __version__
from social_mcp.connectors.base import ConnectorError
from social_mcp.connectors.router import AnalyticsRouter
from social_mcp.mcp.tools import (
    PROMPT_DEFINITIONS,
    TOOL_DEFINITIONS,
    execute_tool,
    render_prompt,
)

SERVER_INFO = {
    "name": "social-analytics-mcp",
    "version": __version__,
}

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")


def _jsonrpc_result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Optional[Any] = None) -> Dict[str, Any]:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class MCPProtocolHandler:
    """Handles MCP JSON-RPC 2.0 requests identically across Streamable HTTP, SSE, and Stdio."""

    def __init__(self, router: AnalyticsRouter) -> None:
        self.router = router

    async def handle_message(
        self,
        message: Dict[str, Any],
        user_id: str,
    ) -> Optional[Dict[str, Any]]:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid JSON-RPC 2.0 request")

        method = message.get("method")
        req_id = message.get("id")
        params = message.get("params") or {}

        # Notifications have no `id` and expect no JSON-RPC response payload
        if req_id is None:
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion")
            negotiated = client_version if client_version in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": SERVER_INFO,
                    "instructions": (
                        "Read-only local Social Analytics MCP Server for YouTube, Instagram, and Facebook. "
                        "Start with `list_connected_accounts` or `get_channel_overview` to inspect performance, "
                        "then drill down with `get_top_and_bottom_performers`, `get_audience_insights`, and `get_comments_sample`."
                    ),
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if not tool_name:
                return _jsonrpc_error(req_id, -32602, "Missing required param 'name'.")
            try:
                data = await execute_tool(self.router, tool_name, arguments, user_id=user_id)
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}],
                        "structuredContent": data,
                        "isError": False,
                    },
                )
            except KeyError as exc:
                return _jsonrpc_error(req_id, -32601, str(exc))
            except (ValueError, ConnectorError) as exc:
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, indent=2)}],
                        "isError": True,
                    },
                )
            except Exception as exc:  # pragma: no cover - defensive fallback
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": json.dumps({"error": f"Unexpected tool failure: {exc}"})}],
                        "isError": True,
                    },
                )

        if method == "prompts/list":
            return _jsonrpc_result(req_id, {"prompts": PROMPT_DEFINITIONS})

        if method == "prompts/get":
            prompt_name = params.get("name")
            arguments = params.get("arguments") or {}
            if not prompt_name:
                return _jsonrpc_error(req_id, -32602, "Missing required param 'name'.")
            try:
                prompt_result = render_prompt(prompt_name, arguments)
                return _jsonrpc_result(req_id, prompt_result)
            except KeyError as exc:
                return _jsonrpc_error(req_id, -32601, str(exc))

        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": []})

        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
