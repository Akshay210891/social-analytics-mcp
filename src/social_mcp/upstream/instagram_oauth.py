"""Hop 1: Standalone Instagram API with Instagram Login (no Facebook Page required, strictly read-only)."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from social_mcp.config import Settings
from social_mcp.upstream.google_oauth import UpstreamOAuthError

INSTAGRAM_AUTH_URL = "https://www.instagram.com/oauth/authorize"
INSTAGRAM_SHORT_TOKEN_URL = "https://api.instagram.com/oauth/access_token"
INSTAGRAM_GRAPH_HOST = "https://graph.instagram.com"

# Strictly read-only scopes for Business Login for Instagram (no publishing, DMs, or comment moderation)
INSTAGRAM_DIRECT_READONLY_SCOPES: List[str] = [
    "instagram_business_basic",
    "instagram_business_manage_insights",
]


def build_instagram_authorize_url(settings: Settings, state: str) -> str:
    if not settings.instagram_configured:
        raise UpstreamOAuthError(
            "INSTAGRAM_APP_ID and INSTAGRAM_APP_SECRET must be set in .env before connecting Instagram directly."
        )
    params = {
        "client_id": settings.instagram_app_id,
        "redirect_uri": settings.instagram_redirect_uri,
        "response_type": "code",
        "scope": ",".join(INSTAGRAM_DIRECT_READONLY_SCOPES),
        "state": state,
    }
    return f"{INSTAGRAM_AUTH_URL}?{urlencode(params)}"


async def exchange_instagram_code(
    settings: Settings,
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchange Instagram Login authorization code for a short-lived token,
    then immediately upgrade it to a 60-day long-lived token via graph.instagram.com.
    """
    if not settings.instagram_configured:
        raise UpstreamOAuthError("Instagram Direct OAuth credentials are not configured.")

    # Meta sometimes appends '#_' to the authorization code
    clean_code = code.split("#", 1)[0].strip()

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        short_resp = await http.post(
            INSTAGRAM_SHORT_TOKEN_URL,
            data={
                "client_id": settings.instagram_app_id,
                "client_secret": settings.instagram_app_secret,
                "grant_type": "authorization_code",
                "redirect_uri": settings.instagram_redirect_uri,
                "code": clean_code,
            },
        )
        if short_resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Instagram token exchange failed ({short_resp.status_code}): {short_resp.text}"
            )
        short_data = short_resp.json()
        short_token = short_data["access_token"]
        user_id = str(short_data.get("user_id", ""))

        long_resp = await http.get(
            f"{INSTAGRAM_GRAPH_HOST}/access_token",
            params={
                "grant_type": "ig_exchange_token",
                "client_secret": settings.instagram_app_secret,
                "access_token": short_token,
            },
        )
        if long_resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Instagram long-lived token exchange failed ({long_resp.status_code}): {long_resp.text}"
            )
        long_data = long_resp.json()
        expires_in = int(long_data.get("expires_in", 60 * 24 * 3600))
        return {
            "access_token": long_data["access_token"],
            "expires_at": int(time.time()) + expires_in,
            "user_id": user_id,
            "scopes": list(INSTAGRAM_DIRECT_READONLY_SCOPES),
        }
    finally:
        if owns_client:
            await http.aclose()


async def refresh_instagram_token(
    current_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Proactively refresh a valid long-lived Instagram Login token (must be >24h old and not yet expired).
    """
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.get(
            f"{INSTAGRAM_GRAPH_HOST}/refresh_access_token",
            params={
                "grant_type": "ig_refresh_token",
                "access_token": current_token,
            },
        )
        if resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Instagram token refresh failed ({resp.status_code}): {resp.text}"
            )
        data = resp.json()
        expires_in = int(data.get("expires_in", 60 * 24 * 3600))
        return {
            "access_token": data["access_token"],
            "expires_at": int(time.time()) + expires_in,
        }
    finally:
        if owns_client:
            await http.aclose()


async def discover_instagram_profile(
    settings: Settings,
    access_token: str,
    expires_at: Optional[int],
    fallback_user_id: str = "",
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Fetch the authenticated Instagram Professional account profile via graph.instagram.com."""
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.get(
            f"{INSTAGRAM_GRAPH_HOST}/{settings.meta_graph_api_version}/me",
            params={
                "fields": "user_id,id,username,name,account_type,followers_count,media_count",
                "access_token": access_token,
            },
        )
        if resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Failed to fetch Instagram profile ({resp.status_code}): {resp.text}"
            )
        profile = resp.json()
        ig_id = str(profile.get("user_id") or profile.get("id") or fallback_user_id)
        username = profile.get("username") or ig_id
        return {
            "platform": "instagram",
            "external_id": ig_id,
            "handle": f"@{username}" if not username.startswith("@") else username,
            "display_name": profile.get("name") or f"@{username}",
            "access_token": access_token,
            "refresh_token": access_token,
            "expires_at": expires_at,
            "scopes": list(INSTAGRAM_DIRECT_READONLY_SCOPES),
            "metadata": {
                "auth_provider": "instagram_direct",
                "account_type": profile.get("account_type"),
                "followers_count": int(profile.get("followers_count", 0)),
                "media_count": int(profile.get("media_count", 0)),
            },
        }
    finally:
        if owns_client:
            await http.aclose()
