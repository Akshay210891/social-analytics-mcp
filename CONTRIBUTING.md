# Contributing to Social Analytics MCP

Thank you for your interest in contributing! This project aims to stay **100% local-first, strictly read-only, free, and privacy-respecting**.

## Development Setup

```bash
git clone https://github.com/Akshay210891/social-analytics-mcp.git
cd social-analytics-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip setuptools wheel
pip install -e ".[dev]"
pytest -v
```

## Guidelines

1. **Read-Only First**: Do not add publishing, editing, deleting, or ad-spend write endpoints. Analytics & insights only.
2. **Zero Credential Leaks**: Never log access tokens, refresh tokens, or client secrets. Keep all storage encrypted at rest in `EncryptedVault`.
3. **Python 3.9+ Compatibility**: Keep `from __future__ import annotations` and standard `typing` imports in Pydantic models so macOS default Python 3.9 works out of the box.
4. **Tests Required**: Add mocked unit tests (`pytest` + `respx`) for any new connector, metric, or auth change.

## Ideas for Contributions

- Additional read-only connectors (TikTok Organic, LinkedIn Pages, Threads, X/Twitter, Substack)
- Additional creator-growth MCP prompts & playbooks
- CSV / Markdown report export helpers
