"""Tests for isolated per-account silos (profiles), global MCP config installer, and project silo rules."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from social_mcp.cli import main as cli_main
from social_mcp.config import load_settings, validate_profile_name
from social_mcp.storage.vault import EncryptedVault


def test_profile_name_validation() -> None:
    assert validate_profile_name("brand-a") == "brand-a"
    assert validate_profile_name("client_01") == "client_01"
    with pytest.raises(ValueError):
        validate_profile_name("../escape")
    with pytest.raises(ValueError):
        validate_profile_name("bad name with spaces")


def test_silo_vault_and_key_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOCIAL_MCP_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SOCIAL_MCP_VAULT_KEY", raising=False)

    s_a = load_settings(profile="brand-a")
    s_b = load_settings(profile="brand-b")

    # Separate directories, separate SQLite files, and separate Fernet keys
    assert s_a.data_dir != s_b.data_dir
    assert s_a.db_path != s_b.db_path
    assert s_a.vault_key != s_b.vault_key

    v_a = EncryptedVault(db_path=s_a.db_path, vault_key=s_a.vault_key)
    v_b = EncryptedVault(db_path=s_b.db_path, vault_key=s_b.vault_key)

    v_a.upsert_upstream_account(
        platform="youtube",
        external_id="UC_BRAND_A",
        handle="@branda",
        display_name="Brand A Channel",
        access_token="secret-token-brand-a",
        expires_at=int(time.time()) + 3600,
    )

    # Brand B sees ZERO accounts from Brand A
    assert len(v_a.list_upstream_accounts()) == 1
    assert len(v_b.list_upstream_accounts()) == 0

    # Brand B's encryption key cannot decrypt Brand A's vault
    wrong_key_vault = EncryptedVault(db_path=s_a.db_path, vault_key=s_b.vault_key)
    with pytest.raises(Exception):
        wrong_key_vault.list_upstream_accounts()


def test_mcp_config_merge_preserves_existing_servers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOCIAL_MCP_DATA_DIR", str(tmp_path / "data"))
    cfg_file = tmp_path / "mcp_config.json"
    cfg_file.write_text(
        json.dumps({"mcpServers": {"existing-server": {"command": "echo", "args": ["ok"]}}}),
        encoding="utf-8",
    )

    rc = cli_main(
        [
            "mcp-config",
            "--profile",
            "brand-a",
            "--profile",
            "brand-b",
            "--install-antigravity",
            "--config-path",
            str(cfg_file),
        ]
    )
    assert rc == 0

    merged = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert "existing-server" in merged["mcpServers"]
    assert "social-analytics-brand-a" in merged["mcpServers"]
    assert "social-analytics-brand-b" in merged["mcpServers"]
    assert merged["mcpServers"]["social-analytics-brand-a"]["args"] == ["stdio", "--profile", "brand-a"]
    assert merged["mcpServers"]["social-analytics-brand-b"]["args"] == ["stdio", "--profile", "brand-b"]

    # Also verify empty existing file works cleanly
    empty_cfg = tmp_path / "empty_mcp_config.json"
    empty_cfg.write_text("", encoding="utf-8")
    assert cli_main(["mcp-config", "--profile", "default", "--install-antigravity", "--config-path", str(empty_cfg)]) == 0
    assert "social-analytics" in json.loads(empty_cfg.read_text(encoding="utf-8"))["mcpServers"]


def test_init_project_rule(tmp_path: Path) -> None:
    project_dir = tmp_path / "my-brand-a-project"
    project_dir.mkdir()
    rc = cli_main(["init-project-rule", "--profile", "brand-a", "--project-dir", str(project_dir)])
    assert rc == 0

    rule_file = project_dir / ".agents" / "rules" / "social-analytics-silo.md"
    assert rule_file.exists()
    content = rule_file.read_text(encoding="utf-8")
    assert "trigger: always_on" in content
    assert "social-analytics-brand-a" in content


def test_cross_workspace_env_loading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_root = tmp_path / "data"
    profile_dir = data_root / "profiles" / "faceless-channel"
    profile_dir.mkdir(parents=True)
    (profile_dir / ".env").write_text(
        "GOOGLE_CLIENT_ID=faceless-google-id\nGOOGLE_CLIENT_SECRET=faceless-google-secret\n",
        encoding="utf-8",
    )

    other_workspace = tmp_path / "other-project"
    other_workspace.mkdir()
    monkeypatch.chdir(other_workspace)
    monkeypatch.setenv("SOCIAL_MCP_DATA_DIR", str(data_root))
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)

    s = load_settings(profile="faceless-channel")
    assert s.profile == "faceless-channel"
    assert s.google_client_id == "faceless-google-id"
    assert s.google_configured is True


def test_install_skill(tmp_path: Path) -> None:
    dest = tmp_path / "skills" / "channel-insights"
    rc = cli_main(["install-skill", "--dest", str(dest)])
    assert rc == 0
    assert (dest / "SKILL.md").is_file()
    assert (dest / "references" / "benchmarks.md").is_file()
    assert "name: channel-insights" in (dest / "SKILL.md").read_text(encoding="utf-8")


def test_local_tls_cert_generation(tmp_path: Path) -> None:
    from social_mcp.cli import ensure_local_tls_cert

    cert_path, key_path = ensure_local_tls_cert(tmp_path)
    assert cert_path.is_file()
    assert key_path.is_file()
    assert b"BEGIN CERTIFICATE" in cert_path.read_bytes()
    assert b"BEGIN RSA PRIVATE KEY" in key_path.read_bytes()
    assert (key_path.stat().st_mode & 0o777) == 0o600


def test_verify_loopback_callback_host(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    from social_mcp.cli import verify_loopback_callback_host

    assert verify_loopback_callback_host("127.0.0.1") == ["127.0.0.1"]
    assert verify_loopback_callback_host("localhost") == ["localhost"]
    assert verify_loopback_callback_host("::1") == ["::1"]

    # Valid loopback domain (e.g. localtest.me or /etc/hosts alias -> 127.0.0.1)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))],
    )
    assert verify_loopback_callback_host("localtest.me") == ["127.0.0.1"]

    # Hijacked or external domain resolving to a public IP must be rejected
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))],
    )
    with pytest.raises(ValueError, match="non-loopback"):
        verify_loopback_callback_host("evil.example.com")

    # CLI refuses to start when --callback-host points to a non-loopback IP
    rc = cli_main(["serve", "--callback-host", "evil.example.com"])
    assert rc == 2

    # Unresolvable hostname must also be rejected
    def _fail_dns(host: str, port: object) -> None:
        raise socket.gaierror("nodename nor servname provided")

    monkeypatch.setattr(socket, "getaddrinfo", _fail_dns)
    with pytest.raises(ValueError, match="DNS resolution failed"):
        verify_loopback_callback_host("nonexistent.invalid")


def test_install_project_workspace_plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOCIAL_MCP_DATA_DIR", str(tmp_path / "data"))
    proj = tmp_path / "BrandAWorkspace"
    proj.mkdir()

    rc = cli_main(["install-project", "--profile", "brand-a", "--project-dir", str(proj)])
    assert rc == 0

    plugin_dir = proj / ".agents" / "plugins" / "social-analytics-brand-a"
    assert (plugin_dir / "plugin.json").is_file()
    assert json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8")) == {
        "name": "social-analytics-brand-a"
    }

    plugin_mcp = json.loads((plugin_dir / "mcp_config.json").read_text(encoding="utf-8"))
    assert list(plugin_mcp["mcpServers"].keys()) == ["social-analytics-brand-a"]
    srv = plugin_mcp["mcpServers"]["social-analytics-brand-a"]
    assert "--profile" in srv["args"] and "brand-a" in srv["args"]
    assert srv["env"]["SOCIAL_MCP_PROFILE"] == "brand-a"

    rule_file = proj / ".agents" / "rules" / "social-analytics-silo.md"
    assert rule_file.is_file()
    assert "social-analytics-brand-a" in rule_file.read_text(encoding="utf-8")
