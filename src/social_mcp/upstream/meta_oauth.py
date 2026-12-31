"""Hop 1: Meta OAuth 2.0 (strictly read-only Instagram Insights & Facebook Page Insights)."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from social_mcp.config import Settings
from social_mcp.upstream.google_oauth import UpstreamOAuthError

# Strictly read-only Facebook Page scopes
FB_PAGE_READONLY_SCOPES: List[str] = [
    "pages_show_list",
    "pages_read_engagement",
    "read_insights",
]

# Combined scopes when using Facebook Login for both Facebook Pages + linked Instagram
META_READONLY_SCOPES: List[str] = [
    *FB_PAGE_READONLY_SCOPES,
    "instagram_basic",
    "instagram_manage_insights",
]


def _graph_base(settings: Settings) -> str:
    return f"https://graph.facebook.com/{settings.meta_graph_api_version}"


def build_meta_authorize_url(
    settings: Settings,
    state: str,
    include_linked_instagram: bool = False,
) -> str:
    if not settings.meta_configured:
        raise UpstreamOAuthError(
            "META_APP_ID and META_APP_SECRET must be set in .env before connecting Facebook."
        )
    scopes = META_READONLY_SCOPES if include_linked_instagram else FB_PAGE_READONLY_SCOPES
    params = {
        "client_id": settings.meta_app_id,
        "redirect_uri": settings.meta_redirect_uri,
        "response_type": "code",
        "scope": ",".join(scopes),
        "state": state,
    }
    return f"https://www.facebook.com/{settings.meta_graph_api_version}/dialog/oauth?{urlencode(params)}"


async def exchange_meta_code(
    settings: Settings,
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Exchange Meta code for a short-lived token, then upgrade to a 60-day long-lived user token."""
    if not settings.meta_configured:
        raise UpstreamOAuthError("Meta OAuth credentials are not configured.")

    base = _graph_base(settings)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        # Step 1: Exchange code for short-lived user token
        short_resp = await http.get(
            f"{base}/oauth/access_token",
            params={
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "redirect_uri": settings.meta_redirect_uri,
                "code": code,
            },
        )
        if short_resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Meta token exchange failed ({short_resp.status_code}): {short_resp.text}"
            )
        short_token = short_resp.json()["access_token"]

        # Step 2: Upgrade to 60-day long-lived user token
        long_resp = await http.get(
            f"{base}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "fb_exchange_token": short_token,
            },
        )
        if long_resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Meta long-lived token exchange failed ({long_resp.status_code}): {long_resp.text}"
            )
        long_data = long_resp.json()
        expires_in = int(long_data.get("expires_in", 60 * 24 * 3600))
        return {
            "access_token": long_data["access_token"],
            "expires_at": int(time.time()) + expires_in,
            "scopes": list(META_READONLY_SCOPES),
        }
    finally:
        if owns_client:
            await http.aclose()


async def refresh_meta_long_lived_token(
    settings: Settings,
    current_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Extend a long-lived Meta token before expiration."""
    if not settings.meta_configured:
        raise UpstreamOAuthError("Meta OAuth credentials are not configured.")
    base = _graph_base(settings)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.get(
            f"{base}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "fb_exchange_token": current_token,
            },
        )
        if resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Meta token refresh failed ({resp.status_code}): {resp.text}"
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


async def discover_meta_accounts(
    settings: Settings,
    user_access_token: str,
    user_expires_at: Optional[int],
    client: Optional[httpx.AsyncClient] = None,
) -> List[Dict[str, Any]]:
    """
    Discover Facebook Pages and their linked Instagram Business/Creator accounts.

    Returns a normalized list of accounts ready to upsert into EncryptedVault.
    Note: Page access tokens derived from a long-lived user token do not expire
    unless permissions are revoked.
    """
    base = _graph_base(settings)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        fields_with_ig = (
            "id,name,username,fan_count,followers_count,access_token,"
            "instagram_business_account{id,username,name,followers_count,media_count}"
        )
        fields_fb_only = "id,name,username,fan_count,followers_count,access_token"
        resp = await http.get(
            f"{base}/me/accounts",
            params={"fields": fields_with_ig, "limit": "100"},
            headers={"Authorization": f"Bearer {user_access_token}"},
        )
        if resp.status_code >= 400:
            # Retry with strictly Facebook Page fields when instagram_basic is not granted
            resp = await http.get(
                f"{base}/me/accounts",
                params={"fields": fields_fb_only, "limit": "100"},
                headers={"Authorization": f"Bearer {user_access_token}"},
            )
        if resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Failed to discover Meta Pages/Instagram accounts ({resp.status_code}): {resp.text}"
            )
        pages = list(resp.json().get("data", []))
        seen_ids = {str(p["id"]) for p in pages if p.get("id")}

        # Meta Graph API quirk: Business-Portfolio / granular-scope Pages can be omitted from /me/accounts
        # even when granted in OAuth. Inspect /debug_token granular_scopes.target_ids and fetch missing Pages directly.
        if settings.meta_configured:
            try:
                app_token = f"{settings.meta_app_id}|{settings.meta_app_secret}"
                dbg_resp = await http.get(
                    f"{base}/debug_token",
                    params={"input_token": user_access_token},
                    headers={"Authorization": f"Bearer {app_token}"},
                )
                if dbg_resp.status_code < 400:
                    granular = (dbg_resp.json().get("data") or {}).get("granular_scopes") or []
                    candidate_ids: List[str] = []
                    for gs in granular:
                        if str(gs.get("scope") or "").startswith("pages_"):
                            for tid in gs.get("target_ids") or []:
                                tid_s = str(tid).strip()
                                if tid_s and tid_s not in seen_ids and tid_s not in candidate_ids:
                                    candidate_ids.append(tid_s)
                    for pid in candidate_ids:
                        p_resp = await http.get(
                            f"{base}/{pid}",
                            params={"fields": fields_with_ig},
                            headers={"Authorization": f"Bearer {user_access_token}"},
                        )
                        if p_resp.status_code >= 400:
                            p_resp = await http.get(
                                f"{base}/{pid}",
                                params={"fields": fields_fb_only},
                                headers={"Authorization": f"Bearer {user_access_token}"},
                            )
                        if p_resp.status_code < 400:
                            pdata = p_resp.json()
                            if pdata.get("id") and pdata.get("access_token"):
                                pages.append(pdata)
                                seen_ids.add(str(pdata["id"]))
            except Exception:
                pass

        discovered: List[Dict[str, Any]] = []

        for page in pages:
            page_token = page.get("access_token") or user_access_token
            page_id = str(page["id"])
            page_handle = page.get("username") or page_id
            discovered.append(
                {
                    "platform": "facebook",
                    "external_id": page_id,
                    "handle": f"@{page_handle}" if not page_handle.startswith("@") else page_handle,
                    "display_name": page.get("name", page_id),
                    "access_token": page_token,
                    "refresh_token": user_access_token,
                    "expires_at": user_expires_at,
                    "scopes": list(META_READONLY_SCOPES),
                    "metadata": {
                        "fan_count": page.get("fan_count", 0),
                        "followers_count": page.get("followers_count", 0),
                    },
                }
            )

            ig = page.get("instagram_business_account")
            if ig and ig.get("id"):
                ig_id = str(ig["id"])
                ig_username = ig.get("username") or ig_id
                discovered.append(
                    {
                        "platform": "instagram",
                        "external_id": ig_id,
                        "handle": f"@{ig_username}" if not ig_username.startswith("@") else ig_username,
                        "display_name": ig.get("name") or f"@{ig_username}",
                        "access_token": page_token,
                        "refresh_token": user_access_token,
                        "expires_at": user_expires_at,
                        "scopes": list(META_READONLY_SCOPES),
                        "metadata": {
                            "linked_facebook_page_id": page_id,
                            "linked_facebook_page_name": page.get("name"),
                            "followers_count": ig.get("followers_count", 0),
                            "media_count": ig.get("media_count", 0),
                        },
                    }
                )
        return discovered
    finally:
        if owns_client:
            await http.aclose()


def build_meta_unified_instagram_url(settings: Settings, state: str) -> str:
    """
    Build Meta's Instagram API with Unified Login authorization URL (uses Meta App ID + config_id).
    Allows connecting Instagram Professional accounts directly without requiring a linked Facebook Page.
    """
    if not settings.instagram_unified_configured:
        raise UpstreamOAuthError(
            "META_APP_ID, META_APP_SECRET, and META_IG_CONFIG_ID must be set in .env for Instagram Unified Login."
        )
    params = {
        "client_id": settings.meta_app_id,
        "config_id": settings.meta_ig_config_id,
        "redirect_uri": settings.instagram_redirect_uri,
        "response_type": "code",
        "override_default_response_type": "true",
        "prompt": "login",
        "state": state,
    }
    return f"https://www.facebook.com/{settings.meta_graph_api_version}/dialog/oauth?{urlencode(params)}"


async def exchange_meta_unified_instagram_code(
    settings: Settings,
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchange a Meta Unified Login authorization code for a Business Integration System User Access Token
    (or long-lived user token) via graph.facebook.com.
    """
    if not settings.instagram_unified_configured:
        raise UpstreamOAuthError("Meta Instagram Unified Login credentials are not configured.")

    clean_code = code.split("#", 1)[0].strip()
    base = _graph_base(settings)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.get(
            f"{base}/oauth/access_token",
            params={
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "redirect_uri": settings.instagram_redirect_uri,
                "code": clean_code,
            },
        )
        if resp.status_code >= 400:
            raise UpstreamOAuthError(
                f"Meta Unified Login token exchange failed ({resp.status_code}): {resp.text}"
            )
        data = resp.json()
        access_token = data["access_token"]
        expires_in = data.get("expires_in")

        # System User Access Tokens (SUAT) returned by Unified Login typically have no expires_in.
        # If a short-lived user token was returned instead, upgrade it to a 60-day long-lived token.
        expires_at: Optional[int] = None
        if isinstance(expires_in, (int, float)) and expires_in > 0:
            if expires_in < 7 * 86400:
                long_resp = await http.get(
                    f"{base}/oauth/access_token",
                    params={
                        "grant_type": "fb_exchange_token",
                        "client_id": settings.meta_app_id,
                        "client_secret": settings.meta_app_secret,
                        "fb_exchange_token": access_token,
                    },
                )
                if long_resp.status_code < 400:
                    long_data = long_resp.json()
                    access_token = long_data.get("access_token", access_token)
                    expires_in = long_data.get("expires_in", expires_in)
            expires_at = int(time.time()) + int(expires_in)

        return {
            "access_token": access_token,
            "expires_at": expires_at,
            "scopes": ["instagram_basic", "instagram_manage_insights"],
        }
    finally:
        if owns_client:
            await http.aclose()


async def discover_unified_instagram_accounts(
    settings: Settings,
    access_token: str,
    expires_at: Optional[int],
    client: Optional[httpx.AsyncClient] = None,
) -> List[Dict[str, Any]]:
    """
    Discover Instagram Professional accounts shared via Meta Unified Login.
    Queries `me/assigned_instagram_accounts` first, then falls back to `me/accounts` if needed.
    """
    base = _graph_base(settings)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        discovered: List[Dict[str, Any]] = []
        seen_ids: set = set()

        resp = await http.get(
            f"{base}/me/assigned_instagram_accounts",
            params={
                "fields": "id,username,name,followers_count,follows_count,media_count",
                "access_token": access_token,
            },
        )
        if resp.status_code < 400:
            for ig in resp.json().get("data", []):
                ig_id = str(ig.get("id") or "")
                if not ig_id or ig_id in seen_ids:
                    continue
                seen_ids.add(ig_id)
                username = ig.get("username") or ig_id
                discovered.append(
                    {
                        "platform": "instagram",
                        "external_id": ig_id,
                        "handle": f"@{username}" if not username.startswith("@") else username,
                        "display_name": ig.get("name") or f"@{username}",
                        "access_token": access_token,
                        "refresh_token": access_token,
                        "expires_at": expires_at,
                        "scopes": ["instagram_basic", "instagram_manage_insights"],
                        "metadata": {
                            "auth_provider": "meta_unified_login",
                            "followers_count": int(ig.get("followers_count", 0)),
                            "media_count": int(ig.get("media_count", 0)),
                        },
                    }
                )

        if not discovered:
            # Fallback for linked Page-backed IG accounts authorized through the same dialog
            fallback_accounts = await discover_meta_accounts(
                settings,
                user_access_token=access_token,
                user_expires_at=expires_at,
                client=http,
            )
            discovered = [a for a in fallback_accounts if a.get("platform") == "instagram"]

        if not discovered:
            raise UpstreamOAuthError(
                "Unified Login succeeded, but no Instagram accounts were returned. "
                "Make sure you selected your Instagram Professional account during login."
            )
        return discovered
    finally:
        if owns_client:
            await http.aclose()
