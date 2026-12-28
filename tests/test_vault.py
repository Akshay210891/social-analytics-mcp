"""Tests for EncryptedVault: encryption at rest, token lifecycle, and hashed API keys."""

from __future__ import annotations

import sqlite3
import time

from social_mcp.storage.vault import EncryptedVault


def test_upstream_tokens_encrypted_at_rest(vault: EncryptedVault) -> None:
    secret_access = "ya29.SUPER_SECRET_ACCESS_TOKEN_12345"
    secret_refresh = "1//SUPER_SECRET_REFRESH_TOKEN_67890"

    saved = vault.upsert_upstream_account(
        platform="youtube",
        external_id="UC_TEST_123",
        handle="@testcreator",
        display_name="Test Creator",
        access_token=secret_access,
        refresh_token=secret_refresh,
        expires_at=int(time.time()) + 3600,
        scopes=["https://www.googleapis.com/auth/youtube.readonly"],
        metadata={"subscriber_count": 1000},
    )

    assert saved.access_token == secret_access
    assert saved.refresh_token == secret_refresh
    assert not saved.is_expired

    # Inspect raw SQLite bytes to prove plaintext tokens are NEVER written to disk
    raw_bytes = vault.db_path.read_bytes()
    assert secret_access.encode("utf-8") not in raw_bytes
    assert secret_refresh.encode("utf-8") not in raw_bytes

    # Public summary must never include tokens
    summary = saved.public_summary()
    assert "access_token" not in summary
    assert "refresh_token" not in summary
    assert summary["has_refresh_token"] is True


def test_upsert_preserves_existing_refresh_token(vault: EncryptedVault) -> None:
    vault.upsert_upstream_account(
        platform="youtube",
        external_id="UC_KEEP_RT",
        handle="@keep",
        display_name="Keep RT",
        access_token="access-v1",
        refresh_token="refresh-original",
        expires_at=int(time.time()) + 1000,
    )
    updated = vault.upsert_upstream_account(
        platform="youtube",
        external_id="UC_KEEP_RT",
        handle="@keep",
        display_name="Keep RT Renamed",
        access_token="access-v2",
        refresh_token=None,
        expires_at=int(time.time()) + 3600,
    )
    assert updated.access_token == "access-v2"
    assert updated.refresh_token == "refresh-original"
    assert updated.display_name == "Keep RT Renamed"


def test_api_key_hashing_and_revocation(vault: EncryptedVault) -> None:
    raw_key, meta = vault.create_api_key(name="Local Antigravity")
    assert raw_key.startswith("smcp_live_")

    # Plaintext API key must not exist in SQLite
    conn = sqlite3.connect(str(vault.db_path))
    rows = conn.execute("SELECT key_hash FROM api_keys").fetchall()
    conn.close()
    assert rows and rows[0][0] != raw_key

    principal = vault.authenticate_bearer(raw_key)
    assert principal is not None
    assert principal["auth_method"] == "static_api_key"
    assert principal["key_id"] == meta["id"]

    # Revoke and ensure immediate rejection
    assert vault.revoke_api_key(meta["id"]) is True
    assert vault.authenticate_bearer(raw_key) is None


def test_upstream_state_single_use(vault: EncryptedVault) -> None:
    state = vault.create_upstream_state(provider="google")
    assert vault.consume_upstream_state(state, provider="meta") is None
    assert vault.consume_upstream_state(state, provider="google") == EncryptedVault.DEFAULT_USER_ID
    # Second use fails (replay protection)
    assert vault.consume_upstream_state(state, provider="google") is None
