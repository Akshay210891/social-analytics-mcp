"""MCP HTTP Transports: Streamable HTTP (/mcp) and Legacy SSE (/sse + /messages)."""

from __future__ import annotations

import asyncio
import json
import secrets
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from social_mcp.auth.oauth_server import authenticate_request
from social_mcp.config import Settings
from social_mcp.mcp.protocol import MCPProtocolHandler
from social_mcp.storage.vault import EncryptedVault


def create_mcp_transport_router(
    settings: Settings,
    vault: EncryptedVault,
    handler: MCPProtocolHandler,
) -> APIRouter:
    router = APIRouter(tags=["mcp-transport"])
    sse_sessions: Dict[str, asyncio.Queue] = {}
    sse_session_users: Dict[str, str] = {}

    # ------------------------------------------------------------------
    # Streamable HTTP MCP Endpoint (POST /mcp)
    # ------------------------------------------------------------------
    @router.post("/mcp")
    async def mcp_streamable_http(request: Request) -> Response:
        principal = authenticate_request(request, vault, settings)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}")

        session_id = request.headers.get("mcp-session-id") or secrets.token_hex(16)

        # Support both single JSON-RPC object and JSON-RPC batch arrays
        if isinstance(body, list):
            responses = []
            for item in body:
                res = await handler.handle_message(item, user_id=principal["user_id"])
                if res is not None:
                    responses.append(res)
            if not responses:
                return Response(status_code=202, headers={"Mcp-Session-Id": session_id})
            return JSONResponse(content=responses, headers={"Mcp-Session-Id": session_id})

        result = await handler.handle_message(body, user_id=principal["user_id"])
        if result is None:
            return Response(status_code=202, headers={"Mcp-Session-Id": session_id})
        return JSONResponse(content=result, headers={"Mcp-Session-Id": session_id})

    @router.get("/mcp")
    async def mcp_streamable_info(request: Request) -> JSONResponse:
        authenticate_request(request, vault, settings)
        return JSONResponse(
            content={
                "server": "social-analytics-mcp",
                "transport": "streamable-http",
                "endpoint": f"{settings.base_url}/mcp",
                "sse_endpoint": f"{settings.base_url}/sse",
                "read_only": True,
            }
        )

    # ------------------------------------------------------------------
    # Legacy SSE MCP Endpoint (GET /sse + POST /messages)
    # Compatible with Antigravity `serverUrl` SSE configuration
    # ------------------------------------------------------------------
    @router.get("/sse")
    async def mcp_sse_stream(request: Request) -> StreamingResponse:
        principal = authenticate_request(request, vault, settings)
        session_id = secrets.token_hex(16)
        queue: asyncio.Queue = asyncio.Queue()
        sse_sessions[session_id] = queue
        sse_session_users[session_id] = principal["user_id"]

        api_key_qs = request.query_params.get("api_key")
        messages_url = f"/messages?session_id={session_id}"
        if api_key_qs:
            messages_url += f"&api_key={api_key_qs}"

        async def event_generator():
            try:
                yield f"event: endpoint\ndata: {messages_url}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        payload = await asyncio.wait_for(queue.get(), timeout=20.0)
                        yield f"event: message\ndata: {json.dumps(payload)}\n\n"
                    except asyncio.TimeoutError:
                        # Heartbeat keep-alive comment
                        yield ": keepalive\n\n"
            finally:
                sse_sessions.pop(session_id, None)
                sse_session_users.pop(session_id, None)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @router.post("/messages")
    async def mcp_sse_messages(request: Request, session_id: str) -> Response:
        principal = authenticate_request(request, vault, settings)
        queue = sse_sessions.get(session_id)
        if queue is None:
            raise HTTPException(status_code=404, detail="Unknown or expired SSE session_id.")

        try:
            body: Dict[str, Any] = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}")

        user_id = sse_session_users.get(session_id, principal["user_id"])
        result = await handler.handle_message(body, user_id=user_id)
        if result is not None:
            await queue.put(result)
        return Response(status_code=202)

    return router
