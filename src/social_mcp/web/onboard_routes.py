"""Local-only /onboard dashboard for Hop 1 OAuth (Google/Meta) & Hop 2 API keys."""

from __future__ import annotations

import html
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse

from social_mcp.config import Settings
from social_mcp.storage.vault import EncryptedVault
from social_mcp.upstream.google_oauth import (
    UpstreamOAuthError,
    build_google_authorize_url,
    discover_youtube_channels,
    exchange_google_code,
)
from social_mcp.upstream.instagram_oauth import (
    build_instagram_authorize_url,
    discover_instagram_profile,
    exchange_instagram_code,
)
from social_mcp.upstream.meta_oauth import (
    build_meta_authorize_url,
    build_meta_unified_instagram_url,
    discover_meta_accounts,
    discover_unified_instagram_accounts,
    exchange_meta_code,
    exchange_meta_unified_instagram_code,
)


def create_onboard_router(settings: Settings, vault: EncryptedVault) -> APIRouter:
    router = APIRouter(tags=["onboard-hop1"])

    @router.get("/", response_class=RedirectResponse)
    async def root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/onboard", status_code=302)

    @router.get("/onboard", response_class=HTMLResponse)
    async def onboard_dashboard(
        notice: Optional[str] = Query(None),
        error: Optional[str] = Query(None),
        new_key: Optional[str] = Query(None),
    ) -> HTMLResponse:
        accounts = vault.list_upstream_accounts()
        api_keys = vault.list_api_keys()

        notice_html = (
            f'<div class="alert ok">{html.escape(notice)}</div>' if notice else ""
        )
        error_html = (
            f'<div class="alert err">{html.escape(error)}</div>' if error else ""
        )
        new_key_html = ""
        if new_key:
            safe_k = html.escape(new_key)
            new_key_html = (
                f'<div class="alert keybox">'
                f'<strong>New API Key (copy now — shown once):</strong><br/>'
                f'<code>{safe_k}</code>'
                f"</div>"
            )

        if accounts:
            acc_rows = "".join(
                f"""<tr>
                    <td><span class="pill {html.escape(a.platform)}">{html.escape(a.platform.upper())}</span></td>
                    <td><strong>{html.escape(a.display_name)}</strong><br/><small>{html.escape(a.handle)}</small></td>
                    <td><code>{html.escape(a.id)}</code></td>
                    <td>{"<span class='ok-txt'>Active</span>" if not a.is_expired else "<span class='warn-txt'>Will auto-refresh</span>"}</td>
                    <td>
                        <form method="post" action="/onboard/disconnect" style="margin:0;">
                            <input type="hidden" name="account_id" value="{html.escape(a.id)}" />
                            <button class="btn-sm danger" type="submit">Disconnect</button>
                        </form>
                    </td>
                </tr>"""
                for a in accounts
            )
        else:
            mode_msg = (
                "No live accounts linked yet. <strong>DEMO_MODE=true</strong> is active, so Antigravity/Claude can already query realistic synthetic YouTube, Instagram, and Facebook metrics."
                if settings.demo_mode
                else "No accounts connected yet. Configure Google/Meta OAuth credentials in <code>.env</code> and connect below."
            )
            acc_rows = f'<tr><td colspan="5" style="color:#94a3b8;">{mode_msg}</td></tr>'

        if api_keys:
            key_rows = "".join(
                f"""<tr>
                    <td>{html.escape(k['name'])}</td>
                    <td><code>{html.escape(k['key_prefix'])}</code></td>
                    <td>{"<span class='err-txt'>Revoked</span>" if k['revoked'] else "<span class='ok-txt'>Active</span>"}</td>
                    <td>
                        {"" if k["revoked"] else f'''<form method="post" action="/onboard/keys/revoke" style="margin:0;">
                            <input type="hidden" name="key_id" value="{html.escape(k['id'])}" />
                            <button class="btn-sm danger" type="submit">Revoke</button>
                        </form>'''}
                    </td>
                </tr>"""
                for k in api_keys
            )
        else:
            key_rows = '<tr><td colspan="4" style="color:#94a3b8;">No static API keys yet. Create one below for headless/Bearer auth, or use OAuth PKCE / Stdio.</td></tr>'

        google_btn = (
            '<a class="btn primary" href="/onboard/connect/google">Connect YouTube (Google OAuth)</a>'
            if settings.google_configured
            else f'<span class="btn disabled">YouTube OAuth not configured — set GOOGLE_CLIENT_ID &amp; GOOGLE_CLIENT_SECRET in .env</span>'
        )
        if settings.instagram_unified_configured:
            ig_direct_btn = '<a class="btn primary" href="/onboard/connect/instagram">Connect Instagram (Meta Unified Login — No FB Page Needed)</a>'
        elif settings.instagram_configured:
            ig_direct_btn = '<a class="btn primary" href="/onboard/connect/instagram">Connect Instagram Directly (No FB Page Needed)</a>'
        else:
            ig_direct_btn = '<span class="btn disabled">Instagram Standalone not configured — set META_APP_ID, META_APP_SECRET &amp; META_IG_CONFIG_ID in .env</span>'
        meta_btn = (
            '<a class="btn primary" href="/onboard/connect/meta">Connect Facebook Page (Standalone)</a>'
            if settings.meta_configured
            else f'<span class="btn disabled">Facebook Page OAuth not configured — set META_APP_ID &amp; META_APP_SECRET in .env</span>'
        )
        meta_with_ig_btn = (
            '<a class="btn primary" href="/onboard/connect/meta?include_ig=true">Connect Facebook Page + Linked Instagram</a>'
            if settings.meta_configured
            else ""
        )

        page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Social Analytics MCP — Local Onboarding</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0b1120; color: #e2e8f0; margin: 0; padding: 2rem; }}
    .wrap {{ max-width: 960px; margin: 0 auto; }}
    header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.5rem; flex-wrap: wrap; gap: 1rem; }}
    h1 {{ margin: 0; font-size: 1.6rem; color: #f8fafc; }}
    .badges {{ display: flex; gap: 0.5rem; flex-wrap: wrap; }}
    .badge {{ background: #1e293b; border: 1px solid #334155; color: #93c5fd; padding: 0.3rem 0.7rem; border-radius: 999px; font-size: 0.78rem; font-weight: 600; }}
    .badge.green {{ background: #064e3b; border-color: #047857; color: #6ee7b7; }}
    .card {{ background: #111827; border: 1px solid #1f2937; border-radius: 12px; padding: 1.4rem; margin-bottom: 1.25rem; }}
    h2 {{ margin: 0 0 0.75rem 0; font-size: 1.15rem; color: #f1f5f9; }}
    p {{ color: #94a3b8; font-size: 0.92rem; line-height: 1.5; }}
    .row {{ display: flex; gap: 0.75rem; flex-wrap: wrap; margin: 1rem 0; }}
    .btn {{ display: inline-block; padding: 0.65rem 1rem; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 0.9rem; border: none; cursor: pointer; }}
    .btn.primary {{ background: #2563eb; color: #fff; }}
    .btn.primary:hover {{ background: #1d4ed8; }}
    .btn.disabled {{ background: #1e293b; color: #64748b; border: 1px dashed #334155; cursor: not-allowed; font-weight: 500; }}
    .btn-sm {{ padding: 0.35rem 0.65rem; border-radius: 6px; font-size: 0.8rem; border: none; cursor: pointer; font-weight: 600; }}
    .btn-sm.danger {{ background: #7f1d1d; color: #fecaca; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 0.75rem; font-size: 0.88rem; }}
    th, td {{ text-align: left; padding: 0.65rem 0.5rem; border-bottom: 1px solid #1f2937; }}
    th {{ color: #94a3b8; font-weight: 600; }}
    code {{ background: #0f172a; padding: 0.15rem 0.4rem; border-radius: 5px; font-size: 0.84rem; color: #93c5fd; }}
    .pill {{ padding: 0.2rem 0.5rem; border-radius: 6px; font-size: 0.74rem; font-weight: 700; }}
    .pill.youtube {{ background: #7f1d1d; color: #fca5a5; }}
    .pill.instagram {{ background: #701a75; color: #f0abfc; }}
    .pill.facebook {{ background: #1e3a8a; color: #93c5fd; }}
    .alert {{ padding: 0.85rem 1rem; border-radius: 8px; margin-bottom: 1rem; font-size: 0.9rem; }}
    .alert.ok {{ background: #064e3b; color: #a7f3d0; border: 1px solid #047857; }}
    .alert.err {{ background: #7f1d1d; color: #fecaca; border: 1px solid #b91c1c; }}
    .alert.keybox {{ background: #1e1b4b; color: #e0e7ff; border: 1px solid #4338ca; word-break: break-all; }}
    .ok-txt {{ color: #34d399; font-weight: 600; }}
    .warn-txt {{ color: #fbbf24; font-weight: 600; }}
    .err-txt {{ color: #f87171; font-weight: 600; }}
    input[type=text] {{ background: #0f172a; border: 1px solid #334155; color: #f8fafc; padding: 0.6rem 0.75rem; border-radius: 8px; min-width: 240px; }}
  </style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Social Analytics MCP</h1>
    <div class="badges">
      <span class="badge green">Silo: {html.escape(settings.profile)}</span>
      <span class="badge green">Local-Only ({html.escape(settings.host)}:{settings.port})</span>
      <span class="badge green">Strictly Read-Only</span>
      <span class="badge">Encrypted Vault</span>
      <span class="badge">Demo Mode: {"ON" if settings.demo_mode else "OFF"}</span>
    </div>
  </header>

  {notice_html}
  {error_html}
  {new_key_html}

  <div class="card">
    <h2>Hop 1 — Upstream Platform Connections (YouTube, Instagram, Facebook)</h2>
    <p>OAuth happens directly on Google's, Instagram's, or Meta's domain. Access &amp; refresh tokens are encrypted at rest with Fernet AES in <code>{html.escape(str(settings.db_path))}</code> and never exposed to Antigravity or Claude.</p>
    <div class="row">
      {google_btn}
      {ig_direct_btn}
      {meta_btn}
      {meta_with_ig_btn}
    </div>
    <p style="font-size:0.82rem;">
      Google Redirect URI: <code>{html.escape(settings.google_redirect_uri)}</code><br/>
      Instagram Redirect URI (Unified Login): <code>{html.escape(settings.instagram_redirect_uri)}</code><br/>
      Facebook Page Redirect URI: <code>{html.escape(settings.meta_redirect_uri)}</code>
    </p>
    <table>
      <thead><tr><th>Platform</th><th>Channel / Page</th><th>Account ID</th><th>Token</th><th>Action</th></tr></thead>
      <tbody>{acc_rows}</tbody>
    </table>
  </div>

  <div class="card">
    <h2>Hop 2 — Antigravity &amp; Claude Authentication</h2>
    <p>Connect your agent using <strong>Stdio</strong> (zero ports, recommended for local), <strong>OAuth 2.0 + PKCE + DCR</strong> (<code>{html.escape(settings.base_url)}/.well-known/oauth-authorization-server</code>), or a <strong>Static Bearer API Key</strong> below.</p>
    <p style="font-size:0.85rem;">
      Streamable HTTP MCP: <code>{html.escape(settings.base_url)}/mcp</code> &nbsp;|&nbsp;
      SSE MCP: <code>{html.escape(settings.base_url)}/sse</code>
    </p>
    <form method="post" action="/onboard/keys" class="row">
      <input type="text" name="name" placeholder="Key label (e.g. Antigravity Local)" required />
      <button class="btn primary" type="submit">Generate Bearer API Key</button>
    </form>
    <table>
      <thead><tr><th>Label</th><th>Prefix</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>{key_rows}</tbody>
    </table>
  </div>
</div>
</body>
</html>"""
        return HTMLResponse(content=page)

    @router.get("/onboard/connect/google")
    async def connect_google() -> RedirectResponse:
        state = vault.create_upstream_state(provider="google")
        try:
            url = build_google_authorize_url(settings, state=state)
        except UpstreamOAuthError as exc:
            return RedirectResponse(url=f"/onboard?error={quote(str(exc))}", status_code=302)
        return RedirectResponse(url=url, status_code=302)

    @router.get("/onboard/callback/google")
    async def callback_google(
        code: Optional[str] = Query(None),
        state: Optional[str] = Query(None),
        error: Optional[str] = Query(None),
    ) -> RedirectResponse:
        if error:
            return RedirectResponse(url=f"/onboard?error={quote('Google OAuth error: ' + error)}", status_code=302)
        if not code or not state:
            return RedirectResponse(url="/onboard?error=Missing+code+or+state+parameter", status_code=302)

        user_id = vault.consume_upstream_state(state=state, provider="google")
        if not user_id:
            return RedirectResponse(url="/onboard?error=Invalid+or+expired+OAuth+state", status_code=302)

        try:
            tokens = await exchange_google_code(settings, code=code)
            channels = await discover_youtube_channels(tokens["access_token"])
            for ch in channels:
                vault.upsert_upstream_account(
                    platform="youtube",
                    external_id=ch["external_id"],
                    handle=ch["handle"],
                    display_name=ch["display_name"],
                    access_token=tokens["access_token"],
                    refresh_token=tokens.get("refresh_token"),
                    expires_at=tokens.get("expires_at"),
                    scopes=tokens.get("scopes"),
                    metadata=ch.get("metadata"),
                    user_id=user_id,
                )
            msg = f"Connected {len(channels)} YouTube channel(s) in read-only mode."
            return RedirectResponse(url=f"/onboard?notice={quote(msg)}", status_code=302)
        except UpstreamOAuthError as exc:
            return RedirectResponse(url=f"/onboard?error={quote(str(exc))}", status_code=302)

    @router.get("/onboard/connect/instagram")
    async def connect_instagram() -> RedirectResponse:
        state = vault.create_upstream_state(provider="instagram")
        try:
            if settings.instagram_unified_configured:
                url = build_meta_unified_instagram_url(settings, state=state)
            else:
                url = build_instagram_authorize_url(settings, state=state)
        except UpstreamOAuthError as exc:
            return RedirectResponse(url=f"/onboard?error={quote(str(exc))}", status_code=302)
        return RedirectResponse(url=url, status_code=302)

    @router.get("/onboard/callback/instagram")
    async def callback_instagram(
        code: Optional[str] = Query(None),
        state: Optional[str] = Query(None),
        error: Optional[str] = Query(None),
        error_description: Optional[str] = Query(None),
    ) -> RedirectResponse:
        if error:
            detail = error_description or error
            return RedirectResponse(url=f"/onboard?error={quote('Instagram OAuth error: ' + detail)}", status_code=302)
        if not code or not state:
            return RedirectResponse(url="/onboard?error=Missing+code+or+state+parameter", status_code=302)

        user_id = vault.consume_upstream_state(state=state, provider="instagram")
        if not user_id:
            return RedirectResponse(url="/onboard?error=Invalid+or+expired+OAuth+state", status_code=302)

        try:
            if settings.instagram_unified_configured:
                tokens = await exchange_meta_unified_instagram_code(settings, code=code)
                ig_accounts = await discover_unified_instagram_accounts(
                    settings,
                    access_token=tokens["access_token"],
                    expires_at=tokens.get("expires_at"),
                )
                for acc in ig_accounts:
                    vault.upsert_upstream_account(
                        platform=acc["platform"],
                        external_id=acc["external_id"],
                        handle=acc["handle"],
                        display_name=acc["display_name"],
                        access_token=acc["access_token"],
                        refresh_token=acc.get("refresh_token"),
                        expires_at=acc.get("expires_at"),
                        scopes=acc.get("scopes"),
                        metadata=acc.get("metadata"),
                        user_id=user_id,
                    )
                handles = ", ".join(a["handle"] for a in ig_accounts)
                msg = f"Connected Instagram account(s) {handles} via Meta Unified Login (read-only)."
                return RedirectResponse(url=f"/onboard?notice={quote(msg)}", status_code=302)

            tokens = await exchange_instagram_code(settings, code=code)
            acc = await discover_instagram_profile(
                settings,
                access_token=tokens["access_token"],
                expires_at=tokens.get("expires_at"),
                fallback_user_id=tokens.get("user_id", ""),
            )
            vault.upsert_upstream_account(
                platform=acc["platform"],
                external_id=acc["external_id"],
                handle=acc["handle"],
                display_name=acc["display_name"],
                access_token=acc["access_token"],
                refresh_token=acc.get("refresh_token"),
                expires_at=acc.get("expires_at"),
                scopes=acc.get("scopes"),
                metadata=acc.get("metadata"),
                user_id=user_id,
            )
            msg = f"Connected Instagram account {acc['handle']} directly (no Facebook Page required) in read-only mode."
            return RedirectResponse(url=f"/onboard?notice={quote(msg)}", status_code=302)
        except UpstreamOAuthError as exc:
            return RedirectResponse(url=f"/onboard?error={quote(str(exc))}", status_code=302)

    @router.get("/onboard/connect/meta")
    async def connect_meta(include_ig: bool = Query(False)) -> RedirectResponse:
        state = vault.create_upstream_state(provider="meta")
        try:
            url = build_meta_authorize_url(
                settings,
                state=state,
                include_linked_instagram=include_ig,
            )
        except UpstreamOAuthError as exc:
            return RedirectResponse(url=f"/onboard?error={quote(str(exc))}", status_code=302)
        return RedirectResponse(url=url, status_code=302)

    @router.get("/onboard/callback/meta")
    async def callback_meta(
        code: Optional[str] = Query(None),
        state: Optional[str] = Query(None),
        error: Optional[str] = Query(None),
    ) -> RedirectResponse:
        if error:
            return RedirectResponse(url=f"/onboard?error={quote('Meta OAuth error: ' + error)}", status_code=302)
        if not code or not state:
            return RedirectResponse(url="/onboard?error=Missing+code+or+state+parameter", status_code=302)

        user_id = vault.consume_upstream_state(state=state, provider="meta")
        if not user_id:
            return RedirectResponse(url="/onboard?error=Invalid+or+expired+OAuth+state", status_code=302)

        try:
            tokens = await exchange_meta_code(settings, code=code)
            accounts = await discover_meta_accounts(
                settings,
                user_access_token=tokens["access_token"],
                user_expires_at=tokens.get("expires_at"),
            )
            for acc in accounts:
                vault.upsert_upstream_account(
                    platform=acc["platform"],
                    external_id=acc["external_id"],
                    handle=acc["handle"],
                    display_name=acc["display_name"],
                    access_token=acc["access_token"],
                    refresh_token=acc.get("refresh_token"),
                    expires_at=acc.get("expires_at"),
                    scopes=acc.get("scopes"),
                    metadata=acc.get("metadata"),
                    user_id=user_id,
                )
            msg = f"Connected {len(accounts)} Meta account(s) (Facebook Pages & linked Instagram accounts) in read-only mode."
            return RedirectResponse(url=f"/onboard?notice={quote(msg)}", status_code=302)
        except UpstreamOAuthError as exc:
            return RedirectResponse(url=f"/onboard?error={quote(str(exc))}", status_code=302)

    @router.post("/onboard/disconnect")
    async def disconnect_account(account_id: str = Form(...)) -> RedirectResponse:
        deleted = vault.delete_upstream_account(account_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Account not found.")
        return RedirectResponse(url=f"/onboard?notice={quote('Disconnected ' + account_id)}", status_code=302)

    @router.post("/onboard/keys")
    async def create_key_web(name: str = Form(...)) -> RedirectResponse:
        raw_key, _ = vault.create_api_key(name=name.strip() or "Local Agent")
        return RedirectResponse(
            url=f"/onboard?new_key={quote(raw_key)}&notice={quote('Created static Bearer API key.')}",
            status_code=302,
        )

    @router.post("/onboard/keys/revoke")
    async def revoke_key_web(key_id: str = Form(...)) -> RedirectResponse:
        vault.revoke_api_key(key_id)
        return RedirectResponse(url="/onboard?notice=API+key+revoked.", status_code=302)

    return router
