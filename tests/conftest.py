"""Shared pytest fixtures for isolated temporary vault and FastAPI test clients."""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from social_mcp.app import create_app
from social_mcp.config import Settings
from social_mcp.storage.vault import EncryptedVault


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    key = Fernet.generate_key().decode("utf-8")
    return Settings(
        host="127.0.0.1",
        port=8765,
        base_url="http://127.0.0.1:8765",
        root_data_dir=tmp_path,
        profile="default",
        data_dir=tmp_path,
        db_path=tmp_path / "vault.db",
        vault_key=key,
        demo_mode=True,
        google_client_id="test-google-client-id",
        google_client_secret="test-google-client-secret",
        meta_app_id="test-meta-app-id",
        meta_app_secret="test-meta-app-secret",
        meta_graph_api_version="v21.0",
    )


@pytest.fixture()
def vault(test_settings: Settings) -> EncryptedVault:
    return EncryptedVault(db_path=test_settings.db_path, vault_key=test_settings.vault_key)


@pytest.fixture()
def client(test_settings: Settings) -> TestClient:
    app = create_app(settings=test_settings)
    return TestClient(app)
