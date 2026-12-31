"""Command-line interface for running and managing siloed Social Analytics MCP instances locally."""

from __future__ import annotations

import argparse
import asyncio
import datetime
import ipaddress
import json
import os
import shutil
import socket
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import uvicorn
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from social_mcp.app import create_app
from social_mcp.config import load_settings, validate_profile_name
from social_mcp.mcp.stdio import run_stdio_server
from social_mcp.storage.vault import EncryptedVault


def verify_loopback_callback_host(hostname: str) -> List[str]:
    """
    Verify that a custom OAuth --callback-host (e.g. 'localtest.me' or a local /etc/hosts alias)
    resolves strictly to loopback IP address(es) (127.0.0.0/8 or ::1).
    Protects against third-party DNS hijacking or misconfigured external redirects.
    """
    clean = (hostname or "").strip()
    if not clean:
        raise ValueError("Callback host cannot be empty.")
    if clean in {"127.0.0.1", "localhost", "::1"}:
        return [clean]

    try:
        infos = socket.getaddrinfo(clean, None)
    except socket.gaierror as exc:
        raise ValueError(
            f"Refusing callback host '{clean}': DNS resolution failed ({exc}). "
            "Use '127.0.0.1', 'localhost', or a verified loopback alias (e.g. in /etc/hosts)."
        ) from exc

    resolved_ips: List[str] = []
    non_loopback: List[str] = []
    for info in infos:
        ip_str = str(info[4][0])
        if ip_str not in resolved_ips:
            resolved_ips.append(ip_str)
            try:
                addr = ipaddress.ip_address(ip_str)
            except ValueError:
                non_loopback.append(ip_str)
                continue
            if not addr.is_loopback:
                non_loopback.append(ip_str)

    if not resolved_ips:
        raise ValueError(f"Refusing callback host '{clean}': no IP addresses returned.")
    if non_loopback:
        raise ValueError(
            f"Refusing callback host '{clean}': resolves to non-loopback IP(s) {non_loopback}. "
            "Keep callbacks strictly local (127.0.0.1 / ::1) or pass --allow-non-local explicitly."
        )
    return resolved_ips


def ensure_local_tls_cert(root_data_dir: Path, extra_dns_names: Optional[List[str]] = None) -> Tuple[Path, Path]:
    """
    Generate a local self-signed TLS certificate for 127.0.0.1, localhost, localtest.me, and lvh.me
    so Meta/Instagram HTTPS OAuth callbacks (which require a TLD) work 100% locally without tunnels.
    """
    cert_path = root_data_dir / ".local-cert.pem"
    key_path = root_data_dir / ".local-key.pem"
    if cert_path.is_file() and key_path.is_file() and not extra_dns_names:
        return cert_path, key_path

    root_data_dir.mkdir(parents=True, exist_ok=True)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    dns_names = ["localhost", "localtest.me", "lvh.me"]
    for name in extra_dns_names or []:
        if name not in dns_names:
            dns_names.append(name)
    san_entries: List[Any] = [x509.DNSName(n) for n in dns_names]
    san_entries.append(x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")))
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=730))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .sign(private_key, hashes.SHA256())
    )

    key_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)

    fd_key = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd_key, "wb") as fh:
        fh.write(key_bytes)
    cert_path.write_bytes(cert_bytes)
    return cert_path, key_path


def _build_stdio_server_entry(
    *,
    profile: str,
    root_data_dir: Path,
    demo_mode: bool,
) -> Dict[str, Any]:
    """Build a ready-to-use Antigravity / Claude Desktop Stdio MCP entry for a specific silo."""
    exe = str(Path(sys.argv[0]).resolve())
    if not exe.endswith("social-mcp"):
        exe = str(Path(sys.executable).resolve().parent / "social-mcp")
    return {
        "command": exe,
        "args": ["stdio", "--profile", profile],
        "env": {
            "SOCIAL_MCP_DATA_DIR": str(root_data_dir),
            "SOCIAL_MCP_PROFILE": profile,
            "SOCIAL_MCP_DEMO_MODE": "true" if demo_mode else "false",
        },
    }


def _discover_profiles(root_data_dir: Path) -> List[str]:
    found: List[str] = []
    if (root_data_dir / "vault.db").exists():
        found.append("default")
    profiles_dir = root_data_dir / "profiles"
    if profiles_dir.exists():
        for child in sorted(profiles_dir.iterdir()):
            if child.is_dir() and (child / "vault.db").exists() and child.name not in found:
                found.append(child.name)
    return found or ["default"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="social-mcp",
        description="Local-first, read-only Social Analytics MCP Server with isolated per-account silos.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # serve
    p_serve = sub.add_parser("serve", help="Run the local HTTP/HTTPS/SSE MCP server + /onboard OAuth UI for a silo.")
    p_serve.add_argument("--profile", default=None, help="Isolated account silo name (e.g. 'brand-a', 'personal').")
    p_serve.add_argument("--host", default=None, help="Bind host (defaults to 127.0.0.1).")
    p_serve.add_argument("--port", type=int, default=None, help="Bind port (defaults to 8765).")
    p_serve.add_argument(
        "--https",
        action="store_true",
        help="Serve over local HTTPS (auto-generated self-signed cert for 127.0.0.1/localhost/localtest.me) for Meta OAuth callbacks.",
    )
    p_serve.add_argument(
        "--callback-host",
        default=None,
        help="Hostname used in OAuth redirect URLs while still binding strictly to 127.0.0.1 (e.g. 'localtest.me' for Instagram Direct Login).",
    )
    p_serve.add_argument(
        "--allow-non-local",
        action="store_true",
        help="Explicitly allow binding to a non-loopback address (disabled by default for safety).",
    )

    # stdio
    p_stdio = sub.add_parser("stdio", help="Run MCP over local stdin/stdout (zero open ports, ideal for Antigravity/Claude).")
    p_stdio.add_argument("--profile", default=None, help="Isolated account silo name (defaults to SOCIAL_MCP_PROFILE or 'default').")

    # create-api-key
    p_key = sub.add_parser("create-api-key", help="Mint a static Bearer API key for local HTTP/SSE MCP clients.")
    p_key.add_argument("--profile", default=None, help="Target silo name.")
    p_key.add_argument("--name", default="Antigravity Local", help="Label for this API key.")

    # keygen
    sub.add_parser("keygen", help="Generate a fresh Fernet encryption key for SOCIAL_MCP_VAULT_KEY.")

    # status
    p_status = sub.add_parser("status", help="Show local vault status, connected channels, and configuration summary.")
    p_status.add_argument("--profile", default=None, help="Target silo name.")

    # profiles
    sub.add_parser("profiles", help="List all local account silos and their connected platforms.")

    # mcp-config
    p_cfg = sub.add_parser(
        "mcp-config",
        help="Print or safely install global Antigravity ~/.gemini/config/mcp_config.json entries for one or more silos.",
    )
    p_cfg.add_argument(
        "--profile",
        action="append",
        dest="profiles",
        help="Silo name(s) to include (repeatable, e.g. --profile personal --profile client-a). Defaults to 'default'.",
    )
    p_cfg.add_argument(
        "--demo",
        action="store_true",
        help="Set SOCIAL_MCP_DEMO_MODE=true in the generated MCP config.",
    )
    p_cfg.add_argument(
        "--install-antigravity",
        action="store_true",
        help="Safely merge the generated silo entries into ~/.gemini/config/mcp_config.json (preserving existing servers).",
    )
    p_cfg.add_argument(
        "--config-path",
        default=None,
        help="Optional custom path to mcp_config.json when using --install-antigravity.",
    )

    # init-project-rule
    p_rule = sub.add_parser(
        "init-project-rule",
        help="Pin a specific account silo inside an Antigravity project by writing .agents/rules/social-analytics-silo.md.",
    )
    p_rule.add_argument("--profile", required=True, help="Account silo name to bind to this project.")
    p_rule.add_argument("--project-dir", required=True, help="Root directory of the Antigravity project.")

    # install-project (workspace-local plugin isolation — zero global visibility!)
    p_proj = sub.add_parser(
        "install-project",
        help="Install workspace-local Antigravity plugin (.agents/plugins/social-analytics-<profile>/) and silo rule (zero cross-workspace visibility).",
    )
    p_proj.add_argument("--profile", required=True, help="Account silo name to bind exclusively to this project.")
    p_proj.add_argument("--project-dir", required=True, help="Root directory of the Antigravity workspace.")
    p_proj.add_argument(
        "--demo",
        action="store_true",
        help="Set SOCIAL_MCP_DEMO_MODE=true in the workspace plugin MCP config.",
    )

    # install-skill
    p_skill = sub.add_parser(
        "install-skill",
        help="Install the global channel-insights Antigravity skill into ~/.gemini/config/skills/channel-insights.",
    )
    p_skill.add_argument(
        "--dest",
        default=None,
        help="Optional custom destination directory (defaults to ~/.gemini/config/skills/channel-insights).",
    )

    args = parser.parse_args(argv)

    if args.command == "keygen":
        print(Fernet.generate_key().decode("utf-8"))
        return 0

    if args.command == "profiles":
        base_settings = load_settings()
        names = _discover_profiles(base_settings.root_data_dir)
        report = []
        for name in names:
            s = load_settings(profile=name)
            v = EncryptedVault(db_path=s.db_path, vault_key=s.vault_key)
            accts = v.list_upstream_accounts()
            report.append(
                {
                    "profile": name,
                    "vault_db": str(s.db_path),
                    "connected_count": len(accts),
                    "platforms": sorted({a.platform for a in accts}),
                    "handles": [f"{a.platform}:{a.handle}" for a in accts],
                }
            )
        print(json.dumps({"root_data_dir": str(base_settings.root_data_dir), "profiles": report}, indent=2))
        return 0

    if args.command == "mcp-config":
        base_settings = load_settings()
        target_profiles = [validate_profile_name(p) for p in (args.profiles or ["default"])]
        demo_flag = bool(args.demo or base_settings.demo_mode)

        entries: Dict[str, Any] = {}
        for prof in target_profiles:
            server_key = "social-analytics" if prof == "default" else f"social-analytics-{prof}"
            entries[server_key] = _build_stdio_server_entry(
                profile=prof,
                root_data_dir=base_settings.root_data_dir,
                demo_mode=demo_flag,
            )

        if args.install_antigravity:
            cfg_path = (
                Path(args.config_path).expanduser().resolve()
                if args.config_path
                else Path("~/.gemini/config/mcp_config.json").expanduser()
            )
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            existing: Dict[str, Any] = {}
            if cfg_path.exists():
                raw_cfg = cfg_path.read_text(encoding="utf-8").strip()
                if raw_cfg:
                    existing = json.loads(raw_cfg)
            existing.setdefault("mcpServers", {})
            existing["mcpServers"].update(entries)
            cfg_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
            print(f"Updated {cfg_path} with MCP server(s): {', '.join(entries.keys())}")
            return 0

        print(json.dumps({"mcpServers": entries}, indent=2))
        return 0

    if args.command == "init-project-rule":
        prof = validate_profile_name(args.profile)
        server_key = "social-analytics" if prof == "default" else f"social-analytics-{prof}"
        project_root = Path(args.project_dir).expanduser().resolve()
        rule_dir = project_root / ".agents" / "rules"
        rule_dir.mkdir(parents=True, exist_ok=True)
        rule_file = rule_dir / "social-analytics-silo.md"
        rule_content = (
            "---\n"
            "trigger: always_on\n"
            "---\n\n"
            f"# Social Analytics Account Silo (`{prof}`)\n\n"
            f"This workspace is strictly scoped to the **`{prof}`** social media account silo.\n\n"
            f"- Always use the **`{server_key}`** MCP server for YouTube, Instagram, and Facebook analytics in this project.\n"
            "- Never query other `social-analytics-*` MCP servers from this workspace to prevent cross-account data mixing.\n"
        )
        rule_file.write_text(rule_content, encoding="utf-8")
        print(f"Wrote project silo rule: {rule_file}")
        return 0

    if args.command == "install-project":
        prof = validate_profile_name(args.profile)
        base_settings = load_settings(profile=prof)
        demo_flag = bool(args.demo or base_settings.demo_mode)
        server_key = "social-analytics" if prof == "default" else f"social-analytics-{prof}"
        project_root = Path(args.project_dir).expanduser().resolve()

        entry = _build_stdio_server_entry(
            profile=prof,
            root_data_dir=base_settings.root_data_dir,
            demo_mode=demo_flag,
        )

        # Write official Antigravity workspace-local plugin bundle
        plugin_dir = project_root / ".agents" / "plugins" / server_key
        plugin_dir.mkdir(parents=True, exist_ok=True)
        (plugin_dir / "plugin.json").write_text(
            json.dumps({"name": server_key}, indent=2) + "\n",
            encoding="utf-8",
        )
        plugin_mcp = plugin_dir / "mcp_config.json"
        plugin_mcp.write_text(
            json.dumps({"mcpServers": {server_key: entry}}, indent=2) + "\n",
            encoding="utf-8",
        )

        # Write workspace-local silo rule
        rule_dir = project_root / ".agents" / "rules"
        rule_dir.mkdir(parents=True, exist_ok=True)
        rule_file = rule_dir / "social-analytics-silo.md"
        rule_content = (
            "---\n"
            "trigger: always_on\n"
            "---\n\n"
            f"# Social Analytics Account Silo (`{prof}`)\n\n"
            f"This workspace is strictly isolated to the **`{prof}`** social media account silo.\n\n"
            f"- Always use ONLY this workspace's **`{server_key}`** MCP server for YouTube, Instagram, and Facebook analytics.\n"
            "- Never reference or query any other channel or `social-analytics-*` server.\n"
        )
        rule_file.write_text(rule_content, encoding="utf-8")
        print(f"Installed isolated analytics plugin: {plugin_mcp}")
        print(f"Installed workspace silo rule:       {rule_file}")
        return 0

    if args.command == "install-skill":
        project_root = Path(__file__).resolve().parents[2]
        src_skill = project_root / "skills" / "channel-insights"
        if not src_skill.is_dir():
            print(f"Skill source directory not found: {src_skill}", file=sys.stderr)
            return 1
        dest_dir = (
            Path(args.dest).expanduser().resolve()
            if args.dest
            else Path("~/.gemini/config/skills/channel-insights").expanduser()
        )
        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.copytree(src_skill, dest_dir)
        print(f"Installed Antigravity skill 'channel-insights' to {dest_dir}")
        return 0

    profile_arg = getattr(args, "profile", None)
    settings = load_settings(profile=profile_arg)

    if args.command == "stdio":
        asyncio.run(run_stdio_server(settings))
        return 0

    if args.command == "create-api-key":
        vault = EncryptedVault(db_path=settings.db_path, vault_key=settings.vault_key)
        raw_key, meta = vault.create_api_key(name=args.name)
        print(f"Created Bearer API key for silo '{settings.profile}' (copy now — stored only as SHA-256):")
        print(f"  ID:    {meta['id']}")
        print(f"  Name:  {meta['name']}")
        print(f"  Token: {raw_key}")
        return 0

    if args.command == "status":
        vault = EncryptedVault(db_path=settings.db_path, vault_key=settings.vault_key)
        summary = {
            "profile": settings.profile,
            "base_url": settings.base_url,
            "local_only_loopback": settings.is_loopback,
            "vault_db": str(settings.db_path),
            "demo_mode": settings.demo_mode,
            "google_oauth_configured": settings.google_configured,
            "meta_oauth_configured": settings.meta_configured,
            "connected_accounts": [a.public_summary() for a in vault.list_upstream_accounts()],
            "api_keys": vault.list_api_keys(),
        }
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "serve":
        host = args.host or settings.host
        port = args.port or settings.port
        if host not in {"127.0.0.1", "localhost", "::1"} and not args.allow_non_local:
            print(
                f"Refusing to bind to non-loopback address '{host}' to prevent credential exposure. "
                "Keep 127.0.0.1 or pass --allow-non-local explicitly.",
                file=sys.stderr,
            )
            return 2

        scheme = "https" if args.https else "http"
        public_host = (args.callback_host or host).strip()
        if args.callback_host and not args.allow_non_local:
            try:
                verify_loopback_callback_host(public_host)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
        effective_base_url = f"{scheme}://{public_host}:{port}"
        serve_settings = replace(settings, host=host, port=port, base_url=effective_base_url)

        uvicorn_kwargs: Dict[str, Any] = {"host": host, "port": port, "log_level": "info"}
        if args.https:
            extra_dns = [public_host] if public_host not in {"127.0.0.1", "localhost", "::1"} else None
            cert_path, key_path = ensure_local_tls_cert(serve_settings.root_data_dir, extra_dns_names=extra_dns)
            uvicorn_kwargs["ssl_certfile"] = str(cert_path)
            uvicorn_kwargs["ssl_keyfile"] = str(key_path)

        app = create_app(settings=serve_settings)
        print(f"Social Analytics MCP [silo={serve_settings.profile}] running at {effective_base_url}", flush=True)
        print(f"  Vault DB:        {serve_settings.db_path}", flush=True)
        print(f"  Onboarding UI:   {effective_base_url}/onboard", flush=True)
        print(f"  MCP HTTP:        {effective_base_url}/mcp", flush=True)
        print(f"  MCP SSE:         {effective_base_url}/sse", flush=True)
        print(f"  OAuth Discovery: {effective_base_url}/.well-known/oauth-authorization-server", flush=True)
        if args.https:
            print(
                "  TLS Note:        Using local self-signed cert — click Advanced -> Proceed once in your browser.",
                flush=True,
            )
        uvicorn.run(app, **uvicorn_kwargs)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
