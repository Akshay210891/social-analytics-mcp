"""Local Stdio MCP transport for zero-port Antigravity and Claude Desktop integration."""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Optional

from social_mcp.config import Settings, load_settings
from social_mcp.connectors.router import AnalyticsRouter
from social_mcp.mcp.protocol import MCPProtocolHandler
from social_mcp.storage.vault import EncryptedVault


async def run_stdio_server(settings: Optional[Settings] = None) -> None:
    """
    Run MCP over stdin/stdout (newline-delimited JSON-RPC 2.0).

    Because stdio runs strictly as a local child process of Antigravity or Claude Desktop,
    no HTTP port is opened and credentials never leave the local machine.
    """
    cfg = settings or load_settings()
    vault = EncryptedVault(db_path=cfg.db_path, vault_key=cfg.vault_key)
    router = AnalyticsRouter(settings=cfg, vault=vault)
    handler = MCPProtocolHandler(router=router)

    print(
        f"[social-analytics-mcp] Stdio transport ready (demo_mode={cfg.demo_mode}, db={cfg.db_path})",
        file=sys.stderr,
        flush=True,
    )

    loop = asyncio.get_running_loop()

    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        resp = await handler.handle_message(msg, user_id=EncryptedVault.DEFAULT_USER_ID)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


def main() -> None:
    asyncio.run(run_stdio_server())


if __name__ == "__main__":
    main()
