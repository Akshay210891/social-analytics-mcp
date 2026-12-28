"""End-to-end tests for MCP JSON-RPC protocol over Streamable HTTP (/mcp) and Stdio."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient


def test_mcp_requires_auth_with_oauth_challenge(client: TestClient) -> None:
    resp = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert resp.status_code == 401
    www_auth = resp.headers.get("www-authenticate", "")
    assert "Bearer" in www_auth
    assert "/.well-known/oauth-protected-resource" in www_auth


def test_mcp_http_all_tools_and_prompts_in_demo_mode(client: TestClient) -> None:
    raw_key, _ = client.app.state.vault.create_api_key("Pytest Agent")
    headers = {"Authorization": f"Bearer {raw_key}"}

    # 1. Initialize
    init = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "pytest", "version": "1.0"}},
        },
    )
    assert init.status_code == 200
    assert init.json()["result"]["serverInfo"]["name"] == "social-analytics-mcp"
    assert "Mcp-Session-Id" in init.headers

    # 2. List tools (must expose all 8 read-only analytics tools)
    tools_resp = client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert tools_resp.status_code == 200
    tools = tools_resp.json()["result"]["tools"]
    tool_names = {t["name"] for t in tools}
    assert tool_names == {
        "list_connected_accounts",
        "get_channel_overview",
        "get_content_performance",
        "get_top_and_bottom_performers",
        "get_audience_insights",
        "get_trends_timeseries",
        "get_comments_sample",
        "get_data",
    }
    assert all(t["annotations"]["readOnlyHint"] is True for t in tools)

    # 3. Execute every tool in demo mode
    calls = [
        ("list_connected_accounts", {}),
        ("get_channel_overview", {"platform": "all", "date_preset": "last_28d"}),
        ("get_content_performance", {"platform": "youtube", "limit": 5}),
        ("get_top_and_bottom_performers", {"platform": "all", "metric": "engagement_rate_pct", "top_n": 2}),
        ("get_audience_insights", {"platform": "instagram"}),
        ("get_trends_timeseries", {"platform": "facebook", "date_preset": "last_7d"}),
        ("get_comments_sample", {"platform": "all", "limit": 10}),
        ("get_data", {"platform": "youtube", "metrics": ["views", "watch_time_hours"], "date_preset": "last_7d"}),
    ]
    for idx, (name, args) in enumerate(calls, start=10):
        r = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": name, "arguments": args}},
        )
        assert r.status_code == 200, f"{name} failed: {r.text}"
        res = r.json()["result"]
        assert res["isError"] is False, f"{name} returned error: {res}"
        parsed = json.loads(res["content"][0]["text"])
        assert isinstance(parsed, dict)

    # 4. Prompts list & get
    plist = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 50, "method": "prompts/list"})
    assert plist.status_code == 200
    prompt_names = {p["name"] for p in plist.json()["result"]["prompts"]}
    assert {"weekly_channel_audit", "outlier_postmortem", "content_idea_miner"} == prompt_names

    pget = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 51,
            "method": "prompts/get",
            "params": {"name": "weekly_channel_audit", "arguments": {"date_preset": "last_14d"}},
        },
    )
    assert pget.status_code == 200
    assert "last_14d" in pget.json()["result"]["messages"][0]["content"]["text"]


def test_mcp_stdio_transport_roundtrip(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["SOCIAL_MCP_DATA_DIR"] = str(tmp_path)
    env["SOCIAL_MCP_DEMO_MODE"] = "true"

    requests = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_channel_overview", "arguments": {"platform": "all"}}}),
        ]
    ) + "\n"

    proc = subprocess.run(
        [sys.executable, "-m", "social_mcp.mcp.stdio"],
        input=requests,
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
        check=True,
    )
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    assert len(lines) == 2
    r1 = json.loads(lines[0])
    r2 = json.loads(lines[1])
    assert r1["result"]["serverInfo"]["name"] == "social-analytics-mcp"
    overview = json.loads(r2["result"]["content"][0]["text"])
    assert overview["cross_platform_summary"]["connected_channels"] == 3


def test_onboard_ui_and_health(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["local_only"] is True
    assert health.json()["read_only"] is True

    dash = client.get("/onboard")
    assert dash.status_code == 200
    assert "Social Analytics MCP" in dash.text
    assert "Strictly Read-Only" in dash.text

    # Mint API key from the local dashboard
    mint = client.post("/onboard/keys", data={"name": "Dashboard Key"}, follow_redirects=True)
    assert mint.status_code == 200
    assert "smcp_live_" in mint.text

