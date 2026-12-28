"""Encrypted SQLite vault for Hop 1 (upstream OAuth) and Hop 2 (downstream MCP auth)."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.fernet import Fernet


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class UpstreamAccount:
    """Represents a connected YouTube channel, Instagram Business account, or Facebook Page."""

    id: str
    user_id: str
    platform: str  # "youtube" | "instagram" | "facebook"
    external_id: str  # YouTube channelId, IG user id, or FB Page id
    handle: str
    display_name: str
    access_token: str
    refresh_token: Optional[str]
    expires_at: Optional[int]  # Unix timestamp (seconds)
    scopes: List[str]
    metadata: Dict[str, Any]
    updated_at: int

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        # Refresh 2 minutes early to avoid race conditions
        return time.time() >= (self.expires_at - 120)

    def public_summary(self) -> Dict[str, Any]:
        """Return safe metadata with zero secrets exposed."""
        return {
            "id": self.id,
            "platform": self.platform,
            "external_id": self.external_id,
            "handle": self.handle,
            "display_name": self.display_name,
            "scopes": self.scopes,
            "expires_at": self.expires_at,
            "token_status": "expired_refresh_needed" if self.is_expired else "active",
            "has_refresh_token": bool(self.refresh_token),
            "metadata": self.metadata,
            "updated_at": self.updated_at,
        }


class EncryptedVault:
    """Local encrypted SQLite store for OAuth tokens, DCR clients, and API keys."""

    DEFAULT_USER_ID = "local-owner"

    def __init__(self, db_path: Path, vault_key: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet = Fernet(vault_key.encode("utf-8"))
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        existed = self.db_path.exists()
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS upstream_accounts (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    handle TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    access_token_enc BLOB NOT NULL,
                    refresh_token_enc BLOB,
                    expires_at INTEGER,
                    scopes_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(user_id, platform, external_id)
                );

                CREATE TABLE IF NOT EXISTS upstream_oauth_states (
                    state TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS downstream_clients (
                    client_id TEXT PRIMARY KEY,
                    client_name TEXT NOT NULL,
                    redirect_uris_json TEXT NOT NULL,
                    grant_types_json TEXT NOT NULL,
                    token_endpoint_auth_method TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS downstream_auth_codes (
                    code_hash TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    redirect_uri TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    code_challenge TEXT NOT NULL,
                    code_challenge_method TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS downstream_tokens (
                    token_hash TEXT PRIMARY KEY,
                    token_type TEXT NOT NULL, -- 'access' | 'refresh'
                    client_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_keys (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    key_prefix TEXT NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL,
                    last_used_at INTEGER,
                    revoked INTEGER NOT NULL DEFAULT 0
                );
                """
            )
        if not existed and self.db_path.exists():
            os.chmod(str(self.db_path), 0o600)

    def _encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def _decrypt(self, ciphertext: bytes) -> str:
        return self._fernet.decrypt(ciphertext).decode("utf-8")

    # ------------------------------------------------------------------
    # Hop 1: Upstream OAuth State (CSRF protection)
    # ------------------------------------------------------------------
    def create_upstream_state(self, provider: str, user_id: str = DEFAULT_USER_ID) -> str:
        state = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._connect() as conn:
            # Prune states older than 15 minutes
            conn.execute("DELETE FROM upstream_oauth_states WHERE created_at < ?", (now - 900,))
            conn.execute(
                "INSERT INTO upstream_oauth_states (state, provider, user_id, created_at) VALUES (?, ?, ?, ?)",
                (state, provider, user_id, now),
            )
        return state

    def consume_upstream_state(self, state: str, provider: str) -> Optional[str]:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id, created_at FROM upstream_oauth_states WHERE state = ? AND provider = ?",
                (state, provider),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM upstream_oauth_states WHERE state = ?", (state,))
            if now - int(row["created_at"]) > 900:
                return None
            return str(row["user_id"])

    # ------------------------------------------------------------------
    # Hop 1: Upstream Accounts (YouTube / Instagram / Facebook)
    # ------------------------------------------------------------------
    def upsert_upstream_account(
        self,
        *,
        platform: str,
        external_id: str,
        handle: str,
        display_name: str,
        access_token: str,
        refresh_token: Optional[str] = None,
        expires_at: Optional[int] = None,
        scopes: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        user_id: str = DEFAULT_USER_ID,
    ) -> UpstreamAccount:
        now = int(time.time())
        account_id = f"{platform}:{external_id}"
        access_enc = self._encrypt(access_token)
        refresh_enc = self._encrypt(refresh_token) if refresh_token else None
        scopes_list = scopes or []
        meta_dict = metadata or {}

        with self._connect() as conn:
            # Preserve existing refresh_token if provider omitted it on re-auth
            if refresh_enc is None:
                existing = conn.execute(
                    "SELECT refresh_token_enc FROM upstream_accounts WHERE user_id = ? AND platform = ? AND external_id = ?",
                    (user_id, platform, external_id),
                ).fetchone()
                if existing and existing["refresh_token_enc"]:
                    refresh_enc = existing["refresh_token_enc"]

            conn.execute(
                """
                INSERT INTO upstream_accounts (
                    id, user_id, platform, external_id, handle, display_name,
                    access_token_enc, refresh_token_enc, expires_at,
                    scopes_json, metadata_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, platform, external_id) DO UPDATE SET
                    handle = excluded.handle,
                    display_name = excluded.display_name,
                    access_token_enc = excluded.access_token_enc,
                    refresh_token_enc = COALESCE(excluded.refresh_token_enc, upstream_accounts.refresh_token_enc),
                    expires_at = excluded.expires_at,
                    scopes_json = excluded.scopes_json,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    account_id,
                    user_id,
                    platform,
                    external_id,
                    handle,
                    display_name,
                    access_enc,
                    refresh_enc,
                    expires_at,
                    json.dumps(scopes_list),
                    json.dumps(meta_dict),
                    now,
                ),
            )
        result = self.get_upstream_account(account_id, user_id=user_id)
        assert result is not None
        return result

    def _row_to_account(self, row: sqlite3.Row) -> UpstreamAccount:
        return UpstreamAccount(
            id=str(row["id"]),
            user_id=str(row["user_id"]),
            platform=str(row["platform"]),
            external_id=str(row["external_id"]),
            handle=str(row["handle"]),
            display_name=str(row["display_name"]),
            access_token=self._decrypt(row["access_token_enc"]),
            refresh_token=self._decrypt(row["refresh_token_enc"]) if row["refresh_token_enc"] else None,
            expires_at=int(row["expires_at"]) if row["expires_at"] is not None else None,
            scopes=json.loads(row["scopes_json"]),
            metadata=json.loads(row["metadata_json"]),
            updated_at=int(row["updated_at"]),
        )

    def list_upstream_accounts(
        self,
        platform: Optional[str] = None,
        user_id: str = DEFAULT_USER_ID,
    ) -> List[UpstreamAccount]:
        with self._connect() as conn:
            if platform:
                rows = conn.execute(
                    "SELECT * FROM upstream_accounts WHERE user_id = ? AND platform = ? ORDER BY display_name",
                    (user_id, platform),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM upstream_accounts WHERE user_id = ? ORDER BY platform, display_name",
                    (user_id,),
                ).fetchall()
        return [self._row_to_account(r) for r in rows]

    def get_upstream_account(
        self,
        account_id: str,
        user_id: str = DEFAULT_USER_ID,
    ) -> Optional[UpstreamAccount]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM upstream_accounts WHERE id = ? AND user_id = ?",
                (account_id, user_id),
            ).fetchone()
        return self._row_to_account(row) if row else None

    def update_upstream_tokens(
        self,
        account_id: str,
        access_token: str,
        expires_at: Optional[int],
        refresh_token: Optional[str] = None,
    ) -> None:
        now = int(time.time())
        access_enc = self._encrypt(access_token)
        with self._connect() as conn:
            if refresh_token:
                refresh_enc = self._encrypt(refresh_token)
                conn.execute(
                    """
                    UPDATE upstream_accounts
                    SET access_token_enc = ?, refresh_token_enc = ?, expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (access_enc, refresh_enc, expires_at, now, account_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE upstream_accounts
                    SET access_token_enc = ?, expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (access_enc, expires_at, now, account_id),
                )

    def delete_upstream_account(self, account_id: str, user_id: str = DEFAULT_USER_ID) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM upstream_accounts WHERE id = ? AND user_id = ?",
                (account_id, user_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Hop 2: Downstream Dynamic Client Registration (DCR)
    # ------------------------------------------------------------------
    def register_client(
        self,
        *,
        client_name: str,
        redirect_uris: List[str],
        grant_types: Optional[List[str]] = None,
        token_endpoint_auth_method: str = "none",
    ) -> Dict[str, Any]:
        client_id = f"mcp_{secrets.token_urlsafe(18)}"
        now = int(time.time())
        grants = grant_types or ["authorization_code", "refresh_token"]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO downstream_clients (
                    client_id, client_name, redirect_uris_json,
                    grant_types_json, token_endpoint_auth_method, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    client_id,
                    client_name,
                    json.dumps(redirect_uris),
                    json.dumps(grants),
                    token_endpoint_auth_method,
                    now,
                ),
            )
        return {
            "client_id": client_id,
            "client_name": client_name,
            "redirect_uris": redirect_uris,
            "grant_types": grants,
            "response_types": ["code"],
            "token_endpoint_auth_method": token_endpoint_auth_method,
            "client_id_issued_at": now,
        }

    def get_client(self, client_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM downstream_clients WHERE client_id = ?",
                (client_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "client_id": str(row["client_id"]),
            "client_name": str(row["client_name"]),
            "redirect_uris": json.loads(row["redirect_uris_json"]),
            "grant_types": json.loads(row["grant_types_json"]),
            "token_endpoint_auth_method": str(row["token_endpoint_auth_method"]),
            "created_at": int(row["created_at"]),
        }

    # ------------------------------------------------------------------
    # Hop 2: Downstream OAuth Authorization Codes & Tokens (PKCE S256)
    # ------------------------------------------------------------------
    def create_auth_code(
        self,
        *,
        client_id: str,
        redirect_uri: str,
        scope: str,
        code_challenge: str,
        code_challenge_method: str = "S256",
        user_id: str = DEFAULT_USER_ID,
        ttl_seconds: int = 300,
    ) -> str:
        code = secrets.token_urlsafe(32)
        expires_at = int(time.time()) + ttl_seconds
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO downstream_auth_codes (
                    code_hash, client_id, user_id, redirect_uri, scope,
                    code_challenge, code_challenge_method, expires_at, used
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    sha256_hex(code),
                    client_id,
                    user_id,
                    redirect_uri,
                    scope,
                    code_challenge,
                    code_challenge_method,
                    expires_at,
                ),
            )
        return code

    def consume_auth_code(self, code: str) -> Optional[Dict[str, Any]]:
        code_h = sha256_hex(code)
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM downstream_auth_codes WHERE code_hash = ?",
                (code_h,),
            ).fetchone()
            if not row:
                return None
            if int(row["used"]) != 0 or int(row["expires_at"]) < now:
                return None
            conn.execute(
                "UPDATE downstream_auth_codes SET used = 1 WHERE code_hash = ?",
                (code_h,),
            )
            return dict(row)

    def issue_token_pair(
        self,
        *,
        client_id: str,
        user_id: str,
        scope: str,
        access_ttl: int = 3600,
        refresh_ttl: int = 30 * 24 * 3600,
    ) -> Dict[str, Any]:
        now = int(time.time())
        access_token = f"smcp_at_{secrets.token_urlsafe(32)}"
        refresh_token = f"smcp_rt_{secrets.token_urlsafe(36)}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO downstream_tokens (
                    token_hash, token_type, client_id, user_id, scope, expires_at, revoked, created_at
                ) VALUES (?, 'access', ?, ?, ?, ?, 0, ?)
                """,
                (sha256_hex(access_token), client_id, user_id, scope, now + access_ttl, now),
            )
            conn.execute(
                """
                INSERT INTO downstream_tokens (
                    token_hash, token_type, client_id, user_id, scope, expires_at, revoked, created_at
                ) VALUES (?, 'refresh', ?, ?, ?, ?, 0, ?)
                """,
                (sha256_hex(refresh_token), client_id, user_id, scope, now + refresh_ttl, now),
            )
        return {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": access_ttl,
            "refresh_token": refresh_token,
            "scope": scope,
        }

    def validate_access_token(self, token: str) -> Optional[Dict[str, Any]]:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT client_id, user_id, scope, expires_at
                FROM downstream_tokens
                WHERE token_hash = ? AND token_type = 'access' AND revoked = 0
                """,
                (sha256_hex(token),),
            ).fetchone()
        if not row or int(row["expires_at"]) < now:
            return None
        return {
            "auth_method": "oauth_access_token",
            "client_id": str(row["client_id"]),
            "user_id": str(row["user_id"]),
            "scope": str(row["scope"]),
        }

    def rotate_refresh_token(self, refresh_token: str, client_id: str) -> Optional[Dict[str, Any]]:
        now = int(time.time())
        rt_hash = sha256_hex(refresh_token)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT client_id, user_id, scope, expires_at
                FROM downstream_tokens
                WHERE token_hash = ? AND token_type = 'refresh' AND revoked = 0
                """,
                (rt_hash,),
            ).fetchone()
            if not row or int(row["expires_at"]) < now:
                return None
            if str(row["client_id"]) != client_id:
                return None
            # Revoke old refresh token on rotation
            conn.execute(
                "UPDATE downstream_tokens SET revoked = 1 WHERE token_hash = ?",
                (rt_hash,),
            )
        return self.issue_token_pair(
            client_id=str(row["client_id"]),
            user_id=str(row["user_id"]),
            scope=str(row["scope"]),
        )

    # ------------------------------------------------------------------
    # Hop 2: Static Bearer API Keys (Headless / CLI)
    # ------------------------------------------------------------------
    def create_api_key(self, name: str, user_id: str = DEFAULT_USER_ID) -> Tuple[str, Dict[str, Any]]:
        raw_key = f"smcp_live_{secrets.token_urlsafe(32)}"
        key_id = f"key_{secrets.token_hex(6)}"
        prefix = raw_key[:16] + "..."
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO api_keys (id, user_id, name, key_prefix, key_hash, created_at, revoked)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (key_id, user_id, name, prefix, sha256_hex(raw_key), now),
            )
        return raw_key, {
            "id": key_id,
            "name": name,
            "key_prefix": prefix,
            "created_at": now,
            "revoked": False,
        }

    def list_api_keys(self, user_id: str = DEFAULT_USER_ID) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, key_prefix, created_at, last_used_at, revoked FROM api_keys WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "name": str(r["name"]),
                "key_prefix": str(r["key_prefix"]),
                "created_at": int(r["created_at"]),
                "last_used_at": int(r["last_used_at"]) if r["last_used_at"] is not None else None,
                "revoked": bool(r["revoked"]),
            }
            for r in rows
        ]

    def revoke_api_key(self, key_id: str, user_id: str = DEFAULT_USER_ID) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET revoked = 1 WHERE id = ? AND user_id = ?",
                (key_id, user_id),
            )
            return cur.rowcount > 0

    def validate_api_key(self, raw_key: str) -> Optional[Dict[str, Any]]:
        now = int(time.time())
        k_hash = sha256_hex(raw_key)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, user_id, name FROM api_keys WHERE key_hash = ? AND revoked = 0",
                (k_hash,),
            ).fetchone()
            if not row:
                return None
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (now, row["id"]))
        return {
            "auth_method": "static_api_key",
            "key_id": str(row["id"]),
            "key_name": str(row["name"]),
            "user_id": str(row["user_id"]),
            "scope": "analytics:read",
        }

    def authenticate_bearer(self, bearer_token: str) -> Optional[Dict[str, Any]]:
        """Accept either a Hop-2 OAuth access token or a static Bearer API key."""
        if bearer_token.startswith("smcp_live_"):
            return self.validate_api_key(bearer_token)
        if bearer_token.startswith("smcp_at_"):
            return self.validate_access_token(bearer_token)
        # Fallback: try both
        return self.validate_access_token(bearer_token) or self.validate_api_key(bearer_token)
