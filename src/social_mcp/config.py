"""Configuration loader with strict local-only defaults and isolated per-account silos (profiles)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet
from dotenv import load_dotenv

PROFILE_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def validate_profile_name(profile: str) -> str:
    clean = (profile or "default").strip()
    if not PROFILE_NAME_RE.match(clean):
        raise ValueError(
            f"Invalid profile name '{profile}'. Use 1-64 alphanumeric characters, hyphens, or underscores."
        )
    return clean


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment / .env file."""

    host: str
    port: int
    base_url: str
    root_data_dir: Path
    profile: str
    data_dir: Path
    db_path: Path
    vault_key: str
    demo_mode: bool

    # Hop 1: Upstream Google OAuth (YouTube read-only)
    google_client_id: Optional[str]
    google_client_secret: Optional[str]

    # Hop 1: Upstream Meta OAuth (Facebook Pages + optionally linked Instagram)
    meta_app_id: Optional[str]
    meta_app_secret: Optional[str]
    meta_graph_api_version: str

    # Hop 1: Optional credentials (Meta Unified Login config_id, legacy Instagram Direct, & YouTube API key)
    meta_ig_config_id: Optional[str] = None
    instagram_app_id: Optional[str] = None
    instagram_app_secret: Optional[str] = None
    youtube_api_key: Optional[str] = None

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def meta_configured(self) -> bool:
        return bool(self.meta_app_id and self.meta_app_secret)

    @property
    def instagram_unified_configured(self) -> bool:
        return bool(self.meta_configured and self.meta_ig_config_id)

    @property
    def instagram_configured(self) -> bool:
        return bool(self.instagram_app_id and self.instagram_app_secret)

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.base_url.rstrip('/')}/onboard/callback/google"

    @property
    def meta_redirect_uri(self) -> str:
        return f"{self.base_url.rstrip('/')}/onboard/callback/meta"

    @property
    def instagram_redirect_uri(self) -> str:
        return f"{self.base_url.rstrip('/')}/onboard/callback/instagram"

    @property
    def is_loopback(self) -> bool:
        return self.host in {"127.0.0.1", "localhost", "::1"}


def _ensure_vault_key(data_dir: Path, env_key: Optional[str]) -> str:
    if env_key and env_key.strip():
        key = env_key.strip()
        # Validate it is a proper Fernet key
        Fernet(key.encode("utf-8"))
        return key

    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = data_dir / ".vault.key"
    if key_file.exists():
        key = key_file.read_text(encoding="utf-8").strip()
        Fernet(key.encode("utf-8"))
        return key

    key = Fernet.generate_key().decode("utf-8")
    # Create file with strict 0600 permissions so only the local OS user can read it
    fd = os.open(str(key_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


def _resolve_profile_dir(root_data_dir: Path, profile: str) -> Path:
    """
    Each non-default profile gets its own isolated directory, Fernet key, and SQLite vault
    under `<root_data_dir>/profiles/<profile>/`.
    For 'default', reuse legacy `<root_data_dir>/vault.db` if present, otherwise use
    `<root_data_dir>/profiles/default/`.
    """
    if profile == "default" and (root_data_dir / "vault.db").exists():
        return root_data_dir
    return root_data_dir / "profiles" / profile


def load_settings(
    env_file: Optional[str] = None,
    profile: Optional[str] = None,
) -> Settings:
    """
    Load settings from `.env` files and environment variables.

    Resolution order (highest priority first — existing process env vars always win):
      1. Explicit `env_file` (if provided)
      2. Per-profile `.env` (`<root_data_dir>/profiles/<profile>/.env`)
      3. Project-root `.env` (alongside `src/social_mcp`, so launching `stdio` from any
         other Antigravity project still loads Google/Meta OAuth credentials for token refresh)
      4. Current working directory `.env`
    """
    project_root = Path(__file__).resolve().parents[2]

    if env_file:
        load_dotenv(env_file, override=False)

    # First resolve profile & root_data_dir using env vars + fallback project-root .env
    active_profile = validate_profile_name(
        profile or os.getenv("SOCIAL_MCP_PROFILE", "default")
    )
    default_data_dir = str(project_root / "data")
    root_data_dir = Path(os.getenv("SOCIAL_MCP_DATA_DIR", default_data_dir)).expanduser().resolve()
    data_dir = _resolve_profile_dir(root_data_dir, active_profile)

    # Load optional per-profile .env first, then shared project-root .env, then CWD .env
    for candidate in (
        data_dir / ".env",
        root_data_dir.parent / ".env",
        project_root / ".env",
    ):
        if candidate.is_file():
            load_dotenv(candidate, override=False)
    load_dotenv(override=False)

    # Re-resolve root_data_dir in case .env defined SOCIAL_MCP_DATA_DIR
    root_data_dir = Path(os.getenv("SOCIAL_MCP_DATA_DIR", default_data_dir)).expanduser().resolve()
    data_dir = _resolve_profile_dir(root_data_dir, active_profile)

    host = os.getenv("SOCIAL_MCP_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.getenv("SOCIAL_MCP_PORT", "8765"))
    base_url = os.getenv("SOCIAL_MCP_BASE_URL", f"http://{host}:{port}").rstrip("/")

    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "vault.db"

    # Allow per-profile key env override (SOCIAL_MCP_VAULT_KEY_<PROFILE>) or fallback to local 0600 keyfile
    env_key_specific = os.getenv(f"SOCIAL_MCP_VAULT_KEY_{active_profile.upper().replace('-', '_')}")
    env_key_global = os.getenv("SOCIAL_MCP_VAULT_KEY") if active_profile == "default" else None
    vault_key = _ensure_vault_key(data_dir, env_key_specific or env_key_global)
    demo_mode = _env_bool("SOCIAL_MCP_DEMO_MODE", True)

    return Settings(
        host=host,
        port=port,
        base_url=base_url,
        root_data_dir=root_data_dir,
        profile=active_profile,
        data_dir=data_dir,
        db_path=db_path,
        vault_key=vault_key,
        demo_mode=demo_mode,
        google_client_id=os.getenv("GOOGLE_CLIENT_ID") or None,
        google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET") or None,
        youtube_api_key=os.getenv("YOUTUBE_API_KEY") or None,
        meta_app_id=os.getenv("META_APP_ID") or None,
        meta_app_secret=os.getenv("META_APP_SECRET") or None,
        meta_graph_api_version=os.getenv("META_GRAPH_API_VERSION", "v21.0").strip() or "v21.0",
        meta_ig_config_id=os.getenv("META_IG_CONFIG_ID") or None,
        instagram_app_id=os.getenv("INSTAGRAM_APP_ID") or None,
        instagram_app_secret=os.getenv("INSTAGRAM_APP_SECRET") or None,
    )
