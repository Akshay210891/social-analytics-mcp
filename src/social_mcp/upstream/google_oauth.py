"""Hop 1: Google OAuth 2.0 (strictly read-only YouTube Data & Analytics scopes)."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from social_mcp.config import Settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"

# Strictly GET-only analytics & comment reading in this server.
# Note: YouTube Data API v3 requires `youtube.force-ssl` for OAuth `commentThreads.list`;
# this server never calls any YouTube write endpoints.
YOUTUBE_READONLY_SCOPES: List[str] = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


class UpstreamOAuthError(RuntimeError):
    """Raised when an upstream OAuth token exchange or refresh fails."""


def build_google_authorize_url(settings: Settings, state: str) -> str:
    if not settings.google_configured:
        raise UpstreamOAuthError(
            "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in .env before connecting YouTube."
        )
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(YOUTUBE_READONLY_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


async def exchange_google_code(
    settings: Settings,
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Exchange Google authorization code for access_token + refresh_token."""
    if not settings.google_configured:
        raise UpstreamOAuthError("Google OAuth credentials are not configured.")

    payload = {
        "code": code,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "redirect_uri": settings.google_redirect_uri,
        "grant_type": "authorization_code",
    }
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.post(GOOGLE_TOKEN_URL, data=payload)
        if resp.status_code >= 400:
            raise UpstreamOAuthError(f"Google token exchange failed ({resp.status_code}): {resp.text}")
        data = resp.json()
        expires_in = int(data.get("expires_in", 3600))
        return {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token"),
            "expires_at": int(time.time()) + expires_in,
            "scopes": data.get("scope", " ".join(YOUTUBE_READONLY_SCOPES)).split(),
        }
    finally:
        if owns_client:
            await http.aclose()


async def refresh_google_token(
    settings: Settings,
    refresh_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Silently refresh an expired Google OAuth access token."""
    if not settings.google_configured:
        raise UpstreamOAuthError("Google OAuth credentials are not configured.")

    payload = {
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.post(GOOGLE_TOKEN_URL, data=payload)
        if resp.status_code >= 400:
            raise UpstreamOAuthError(f"Google token refresh failed ({resp.status_code}): {resp.text}")
        data = resp.json()
        expires_in = int(data.get("expires_in", 3600))
        return {
            "access_token": data["access_token"],
            "expires_at": int(time.time()) + expires_in,
            "refresh_token": data.get("refresh_token"),
        }
    finally:
        if owns_client:
            await http.aclose()


async def discover_youtube_channels(
    access_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> List[Dict[str, Any]]:
    """Fetch YouTube channels owned by the authenticated Google account / Brand Account."""
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.get(
            YOUTUBE_CHANNELS_URL,
            params={"part": "snippet,statistics,contentDetails", "mine": "true"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if resp.status_code >= 400:
            raise UpstreamOAuthError(f"Failed to list YouTube channels ({resp.status_code}): {resp.text}")
        items = resp.json().get("items", [])
        channels: List[Dict[str, Any]] = []
        for item in items:
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            uploads_playlist = (
                item.get("contentDetails", {})
                .get("relatedPlaylists", {})
                .get("uploads")
            )
            handle = snippet.get("customUrl") or f"channel/{item['id']}"
            channels.append(
                {
                    "external_id": item["id"],
                    "handle": handle,
                    "display_name": snippet.get("title", item["id"]),
                    "metadata": {
                        "uploads_playlist_id": uploads_playlist,
                        "subscriber_count": int(stats.get("subscriberCount", 0)),
                        "video_count": int(stats.get("videoCount", 0)),
                        "view_count": int(stats.get("viewCount", 0)),
                        "country": snippet.get("country"),
                    },
                }
            )
        return channels
    finally:
        if owns_client:
            await http.aclose()
