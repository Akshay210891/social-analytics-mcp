"""End-to-end tests for Hop 2: MCP OAuth 2.0 Discovery, DCR, PKCE S256, Refresh Rotation & Bearer API Keys."""

from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient


def _make_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def test_oauth_discovery_and_dcr_pkce_flow(client: TestClient) -> None:
    # 1. RFC 9728 Protected Resource Metadata
    pr = client.get("/.well-known/oauth-protected-resource")
    assert pr.status_code == 200
    assert pr.json()["authorization_servers"] == ["http://127.0.0.1:8765"]

    # 2. RFC 8414 Authorization Server Metadata
    as_meta = client.get("/.well-known/oauth-authorization-server")
    assert as_meta.status_code == 200
    meta = as_meta.json()
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert "authorization_code" in meta["grant_types_supported"]
    assert "refresh_token" in meta["grant_types_supported"]
    assert "client_credentials" not in meta["grant_types_supported"]

    # 3. Dynamic Client Registration (DCR)
    dcr = client.post(
        "/oauth/register",
        json={
            "client_name": "Antigravity IDE",
            "redirect_uris": ["http://127.0.0.1:54321/callback"],
        },
    )
    assert dcr.status_code == 201
    client_id = dcr.json()["client_id"]
    assert client_id.startswith("mcp_")

    # 4. Consent page renders
    verifier, challenge = _make_pkce_pair()
    consent = client.get(
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": "http://127.0.0.1:54321/callback",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "analytics:read offline_access",
            "state": "xyz123",
        },
    )
    assert consent.status_code == 200
    assert "Antigravity IDE" in consent.text
    assert "Read-Only" in consent.text

    # 5. User approves consent -> receives auth code
    approve = client.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://127.0.0.1:54321/callback",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "analytics:read offline_access",
            "state": "xyz123",
            "decision": "approve",
        },
        follow_redirects=False,
    )
    assert approve.status_code == 302
    loc = urlparse(approve.headers["location"])
    qs = parse_qs(loc.query)
    assert qs["state"] == ["xyz123"]
    auth_code = qs["code"][0]

    # 6. Wrong PKCE verifier is rejected (and auth code is consumed so it cannot be brute-forced)
    bad = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": auth_code,
            "redirect_uri": "http://127.0.0.1:54321/callback",
            "code_verifier": "wrong-verifier-value",
        },
    )
    assert bad.status_code == 400
    assert bad.json()["error"] == "invalid_grant"

    # 7. Fresh approval + valid PKCE verifier succeeds
    approve2 = client.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://127.0.0.1:54321/callback",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "analytics:read offline_access",
            "state": "abc",
            "decision": "approve",
        },
        follow_redirects=False,
    )
    auth_code2 = parse_qs(urlparse(approve2.headers["location"]).query)["code"][0]

    tok = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": auth_code2,
            "redirect_uri": "http://127.0.0.1:54321/callback",
            "code_verifier": verifier,
        },
    )
    assert tok.status_code == 200
    tok_data = tok.json()
    access_token = tok_data["access_token"]
    refresh_token = tok_data["refresh_token"]
    assert access_token.startswith("smcp_at_")
    assert refresh_token.startswith("smcp_rt_")

    # 8. Access token works on /mcp
    mcp_resp = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
    )
    assert mcp_resp.status_code == 200
    assert mcp_resp.json() == {"jsonrpc": "2.0", "id": 1, "result": {}}

    # 9. Silent refresh token rotation works & revokes previous refresh token
    refreshed = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": refresh_token,
        },
    )
    assert refreshed.status_code == 200
    new_access = refreshed.json()["access_token"]
    assert new_access != access_token

    # Reusing the old refresh token must fail
    reuse = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": refresh_token,
        },
    )
    assert reuse.status_code == 400


def test_client_credentials_rejected(client: TestClient) -> None:
    resp = client.post(
        "/oauth/token",
        data={"grant_type": "client_credentials", "client_id": "any"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "unsupported_grant_type"
