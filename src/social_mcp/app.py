"""FastAPI application factory assembling Hop 1 (Onboard), Hop 2 (OAuth PKCE/DCR), and MCP transports."""

from __future__ import annotations

from typing import Any, Dict, Optional

import httpx
from fastapi import FastAPI

from social_mcp import __version__
from social_mcp.auth.oauth_server import create_oauth_router
from social_mcp.config import Settings, load_settings
from social_mcp.connectors.router import AnalyticsRouter
from social_mcp.mcp.protocol import MCPProtocolHandler
from social_mcp.mcp.transport import create_mcp_transport_router
from social_mcp.storage.vault import EncryptedVault
from social_mcp.web.onboard_routes import create_onboard_router


def create_app(
    settings: Optional[Settings] = None,
    http_client: Optional[httpx.AsyncClient] = None,
) -> FastAPI:
    cfg = settings or load_settings()
    vault = EncryptedVault(db_path=cfg.db_path, vault_key=cfg.vault_key)
    analytics_router = AnalyticsRouter(settings=cfg, vault=vault, http_client=http_client)
    mcp_handler = MCPProtocolHandler(router=analytics_router)

    app = FastAPI(
        title="Social Analytics MCP Server",
        version=__version__,
        description="Local-first, strictly read-only two-hop MCP server for YouTube, Instagram, and Facebook analytics.",
    )

    # Expose components on app.state for tests & inspection
    app.state.settings = cfg
    app.state.vault = vault
    app.state.analytics_router = analytics_router
    app.state.mcp_handler = mcp_handler

    @app.get("/health")
    async def health() -> Dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "profile": cfg.profile,
            "local_only": cfg.is_loopback,
            "read_only": True,
            "demo_mode": cfg.demo_mode,
            "connected_accounts": len(vault.list_upstream_accounts()),
        }

    app.include_router(create_onboard_router(cfg, vault))
    app.include_router(create_oauth_router(cfg, vault))
    app.include_router(create_mcp_transport_router(cfg, vault, mcp_handler))
    return app
