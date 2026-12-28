"""Hop 2: MCP-compliant OAuth 2.0 Authorization Server (PKCE S256 + DCR) & Bearer API Key guard."""

from __future__ import annotations

import base64
import hashlib
import html
import hmac
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from social_mcp.config import Settings
from social_mcp.storage.vault import EncryptedVault


def verify_pkce_s256(code_verifier: str, expected_challenge: str) -> bool:
    """Verify RFC 7636 PKCE S256 code_verifier against stored code_challenge."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, expected_challenge)


class DynamicClientRegistrationRequest(BaseModel):
    client_name: str = Field(default="MCP Client", min_length=1, max_length=120)
    redirect_uris: List[str] = Field(..., min_length=1)
    grant_types: Optional[List[str]] = None
    token_endpoint_auth_method: str = "none"


def authenticate_request(request: Request, vault: EncryptedVault, settings: Settings) -> Dict[str, Any]:
    """
    Validate Bearer token (either Hop-2 OAuth access token or static API key).

    Returns principal dict on success, or raises 401 with MCP-compliant
    WWW-Authenticate resource_metadata header so clients auto-discover OAuth.
    """
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            principal = vault.authenticate_bearer(token)
            if principal:
                return principal

    # Also allow ?api_key=... for legacy SSE clients that cannot set custom headers
    query_key = request.query_params.get("api_key")
    if query_key:
        principal = vault.authenticate_bearer(query_key.strip())
        if principal:
            return principal

    metadata_url = f"{settings.base_url}/.well-known/oauth-protected-resource"
    raise HTTPException(
        status_code=401,
        detail="Missing or invalid Bearer token. Complete OAuth PKCE flow or pass a valid API key.",
        headers={
            "WWW-Authenticate": f'Bearer realm="social-analytics-mcp", resource_metadata="{metadata_url}"'
        },
    )


def create_oauth_router(settings: Settings, vault: EncryptedVault) -> APIRouter:
    router = APIRouter(tags=["mcp-oauth-hop2"])

    @router.get("/.well-known/oauth-protected-resource")
    async def protected_resource_metadata() -> Dict[str, Any]:
        base = settings.base_url
        return {
            "resource": f"{base}/mcp",
            "authorization_servers": [base],
            "bearer_methods_supported": ["header"],
            "scopes_supported": ["analytics:read", "offline_access"],
        }

    @router.get("/.well-known/oauth-authorization-server")
    async def authorization_server_metadata() -> Dict[str, Any]:
        base = settings.base_url
        return {
            "issuer": base,
            "authorization_endpoint": f"{base}/oauth/authorize",
            "token_endpoint": f"{base}/oauth/token",
            "registration_endpoint": f"{base}/oauth/register",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": ["analytics:read", "offline_access"],
        }

    @router.post("/oauth/register", status_code=201)
    async def dynamic_client_registration(payload: DynamicClientRegistrationRequest) -> Dict[str, Any]:
        # Restrict grant types to authorization_code & refresh_token (no client_credentials)
        allowed_grants = {"authorization_code", "refresh_token"}
        requested_grants = payload.grant_types or ["authorization_code", "refresh_token"]
        grants = [g for g in requested_grants if g in allowed_grants]
        if "authorization_code" not in grants:
            grants.insert(0, "authorization_code")

        return vault.register_client(
            client_name=payload.client_name,
            redirect_uris=payload.redirect_uris,
            grant_types=grants,
            token_endpoint_auth_method="none",
        )

    @router.get("/oauth/authorize", response_class=HTMLResponse)
    async def authorize_consent_page(
        response_type: str = Query(...),
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        code_challenge: str = Query(...),
        code_challenge_method: str = Query("S256"),
        scope: str = Query("analytics:read offline_access"),
        state: str = Query(""),
    ) -> HTMLResponse:
        if response_type != "code":
            raise HTTPException(status_code=400, detail="Only response_type=code is supported.")
        if code_challenge_method != "S256":
            raise HTTPException(status_code=400, detail="PKCE S256 is required.")

        client = vault.get_client(client_id)
        if not client:
            raise HTTPException(status_code=400, detail="Unknown client_id. Register via /oauth/register first.")
        if redirect_uri not in client["redirect_uris"]:
            raise HTTPException(status_code=400, detail="redirect_uri is not registered for this client_id.")

        safe_name = html.escape(client["client_name"])
        safe_scope = html.escape(scope)
        safe_redirect = html.escape(redirect_uri)
        safe_client_id = html.escape(client_id)
        safe_challenge = html.escape(code_challenge)
        safe_state = html.escape(state)

        page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Authorize MCP Client — Social Analytics MCP</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f172a; color: #e2e8f0; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 2rem; max-width: 460px; width: 100%; box-shadow: 0 20px 50px rgba(0,0,0,0.4); }}
    h1 {{ font-size: 1.35rem; margin: 0 0 0.5rem 0; color: #f8fafc; }}
    .badge {{ display: inline-block; background: #064e3b; color: #6ee7b7; font-size: 0.78rem; padding: 0.25rem 0.6rem; border-radius: 999px; font-weight: 600; margin-bottom: 1rem; }}
    p {{ color: #cbd5e1; line-height: 1.5; font-size: 0.95rem; }}
    .box {{ background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 0.85rem; margin: 1rem 0; font-size: 0.88rem; }}
    .actions {{ display: flex; gap: 0.75rem; margin-top: 1.5rem; }}
    button {{ flex: 1; padding: 0.75rem 1rem; border-radius: 8px; border: none; font-size: 0.95rem; font-weight: 600; cursor: pointer; }}
    .approve {{ background: #3b82f6; color: white; }}
    .approve:hover {{ background: #2563eb; }}
    .deny {{ background: #334155; color: #e2e8f0; }}
    .deny:hover {{ background: #475569; }}
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">Local-Only • Read-Only Analytics</span>
    <h1>Authorize {safe_name}</h1>
    <p><strong>{safe_name}</strong> wants read-only access to your local Social Analytics MCP server (YouTube, Instagram, and Facebook metrics).</p>
    <div class="box">
      <div><strong>Requested Scopes:</strong> <code>{safe_scope}</code></div>
      <div style="margin-top:0.4rem;"><strong>Redirect URI:</strong> <code>{safe_redirect}</code></div>
      <div style="margin-top:0.4rem;"><strong>Upstream Credentials:</strong> Stay encrypted in your local vault and are never shared with the agent.</div>
    </div>
    <form method="post" action="/oauth/authorize">
      <input type="hidden" name="client_id" value="{safe_client_id}" />
      <input type="hidden" name="redirect_uri" value="{safe_redirect}" />
      <input type="hidden" name="code_challenge" value="{safe_challenge}" />
      <input type="hidden" name="code_challenge_method" value="S256" />
      <input type="hidden" name="scope" value="{safe_scope}" />
      <input type="hidden" name="state" value="{safe_state}" />
      <div class="actions">
        <button class="deny" type="submit" name="decision" value="deny">Deny</button>
        <button class="approve" type="submit" name="decision" value="approve">Allow Read-Only Access</button>
      </div>
    </form>
  </div>
</body>
</html>"""
        return HTMLResponse(content=page)

    @router.post("/oauth/authorize")
    async def authorize_decision(
        client_id: str = Form(...),
        redirect_uri: str = Form(...),
        code_challenge: str = Form(...),
        code_challenge_method: str = Form("S256"),
        scope: str = Form("analytics:read offline_access"),
        state: str = Form(""),
        decision: str = Form("deny"),
    ) -> RedirectResponse:
        client = vault.get_client(client_id)
        if not client or redirect_uri not in client["redirect_uris"]:
            raise HTTPException(status_code=400, detail="Invalid client_id or redirect_uri.")

        sep = "&" if "?" in redirect_uri else "?"
        if decision != "approve":
            params = {"error": "access_denied"}
            if state:
                params["state"] = state
            return RedirectResponse(url=f"{redirect_uri}{sep}{urlencode(params)}", status_code=302)

        code = vault.create_auth_code(
            client_id=client_id,
            redirect_uri=redirect_uri,
            scope=scope,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            user_id=EncryptedVault.DEFAULT_USER_ID,
        )
        params = {"code": code}
        if state:
            params["state"] = state
        return RedirectResponse(url=f"{redirect_uri}{sep}{urlencode(params)}", status_code=302)

    @router.post("/oauth/token")
    async def token_endpoint(
        grant_type: str = Form(...),
        client_id: str = Form(...),
        code: Optional[str] = Form(None),
        redirect_uri: Optional[str] = Form(None),
        code_verifier: Optional[str] = Form(None),
        refresh_token: Optional[str] = Form(None),
    ) -> JSONResponse:
        if grant_type == "client_credentials":
            return JSONResponse(
                status_code=400,
                content={
                    "error": "unsupported_grant_type",
                    "error_description": "client_credentials is not supported; use Authorization Code + PKCE or a static Bearer API key.",
                },
            )

        if grant_type == "authorization_code":
            if not code or not redirect_uri or not code_verifier:
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_request", "error_description": "code, redirect_uri, and code_verifier are required."},
                )
            record = vault.consume_auth_code(code)
            if not record:
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_grant", "error_description": "Authorization code is invalid, expired, or already used."},
                )
            if record["client_id"] != client_id or record["redirect_uri"] != redirect_uri:
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_grant", "error_description": "client_id or redirect_uri mismatch."},
                )
            if not verify_pkce_s256(code_verifier, record["code_challenge"]):
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_grant", "error_description": "PKCE S256 verification failed."},
                )

            tokens = vault.issue_token_pair(
                client_id=client_id,
                user_id=record["user_id"],
                scope=record["scope"],
            )
            return JSONResponse(status_code=200, content=tokens)

        if grant_type == "refresh_token":
            if not refresh_token:
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_request", "error_description": "refresh_token is required."},
                )
            tokens = vault.rotate_refresh_token(refresh_token=refresh_token, client_id=client_id)
            if not tokens:
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_grant", "error_description": "Refresh token is invalid, expired, or revoked."},
                )
            return JSONResponse(status_code=200, content=tokens)

        return JSONResponse(
            status_code=400,
            content={"error": "unsupported_grant_type", "error_description": f"Unsupported grant_type: {grant_type}"},
        )

    return router
