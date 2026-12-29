# Social Analytics MCP — Free Self-Hosted YouTube, Instagram & Facebook MCP Server for Claude, Antigravity & AI Agents

[![CI](https://github.com/Akshay210891/social-analytics-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Akshay210891/social-analytics-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![MCP Compatible](https://img.shields.io/badge/MCP-Stdio%20%7C%20HTTP%20%7C%20SSE-purple.svg)](https://modelcontextprotocol.io/)
[![Read-Only & Local-First](https://img.shields.io/badge/Security-100%25%20Local%20%26%20Read--Only-brightgreen.svg)](#security--two-hop-oauth-architecture)

**Connect Claude Desktop, Claude Code, Google Antigravity, Cursor, Windsurf, or any MCP-compatible AI agent directly to your YouTube, Instagram, and Facebook Page analytics — 100% free, open-source, read-only, and running locally on your own machine.**

Stop exporting CSVs or handing your Google and Meta OAuth tokens to paid third-party SaaS connectors. **Social Analytics MCP** implements a local, self-hosted **two-hop OAuth + Model Context Protocol (MCP) server** with an AES-encrypted SQLite token vault, automatic silent token refresh, multi-brand account silos, and creator-growth analytics tools built specifically so AI agents can audit and grow your channels.

---

## Why Use Social Analytics MCP?

| Feature | **Social Analytics MCP (This Repo)** | Hosted Cloud SaaS MCP Connectors |
| :--- | :--- | :--- |
| **Price** | **100% Free & Open Source (MIT)** — unlimited channels & accounts | Free tier limits; paid monthly plans for multiple accounts |
| **Where OAuth Tokens Live** | **100% local on your machine** (`vault.db`, Fernet AES encrypted, `chmod 600`) | Stored in third-party cloud vaults |
| **Network Exposure** | **Zero open ports** via Stdio (or loopback `127.0.0.1` only) | Cloud-hosted internet endpoints |
| **Safety** | **Strictly read-only analytics** — zero publish/edit/delete endpoints | Often includes write/publish/ad-spend scopes |
| **Multi-Channel Silos** | Cryptographically isolated `--profile` vaults per brand/client project | Shared account workspace |
| **Flexible Meta Setup (FB & IG)** | Supports **Meta Combined (Facebook Page + Linked Instagram in 1 click)**, **Standalone Facebook Page**, or **Standalone Instagram** (no FB Page required) | Usually requires Instagram to be linked to a Facebook Business Page |
| **Zero-Setup Preview** | Built-in **`DEMO_MODE=true`** with realistic YT/IG/FB data | Requires account signup & billing setup |

---

## What Your AI Agent Can Do

Once connected, ask Claude, Antigravity, or Cursor questions like:

- *"Run a weekly channel audit across my YouTube, Instagram, and Facebook accounts."*
- *"Which of my recent videos, Shorts, or Reels are statistical outliers vs my channel median — and what formats should I stop making?"*
- *"Compare my YouTube retention (`avg_view_percentage`) and subscribers gained per 1,000 views across Shorts vs long-form videos."*
- *"Which Instagram Carousels and Reels have the highest save rate and share rate?"*
- *"Mine my recent audience comments and propose 5 data-backed next video ideas with hooks."*
- *"Why did my views drop over the last 14 days? Correlate daily trends with publish dates and traffic sources."*

---

## Security & Two-Hop OAuth Architecture

```mermaid
flowchart LR
    Agent["Claude / Antigravity / Cursor\n(MCP Client)\nNever sees Google/Meta tokens"]
    Server["social-analytics-mcp\nLocal-Only (Stdio or 127.0.0.1)"]
    Vault[("Encrypted Local Vault\nSQLite + Fernet AES\n(chmod 600 per silo)")]
    YT["YouTube Data API v3 &\nYouTube Analytics API v2"]
    IG["Instagram Graph API\n(Direct Login — no FB needed)"]
    FB["Meta Graph API\n(Facebook Page Insights)"]

    Agent -- "Hop 2: MCP Protocol\nStdio (0 ports) / OAuth 2.0 PKCE+DCR / Bearer Key" --> Server
    Server <--> Vault
    Server -- "Hop 1: OAuth 2.0\nAuto-Refreshed Tokens" --> YT
    Server -- "Hop 1: OAuth 2.0\n60-Day Auto-Refresh" --> IG
    Server -- "Hop 1: OAuth 2.0\nLong-Lived Page Tokens" --> FB
```

- **Zero password exposure**: Hop 1 OAuth happens directly on `accounts.google.com`, `instagram.com`, and `facebook.com`.
- **Encrypted at rest**: Upstream access and refresh tokens are encrypted using Fernet (`cryptography`) in local SQLite (`0600` file permissions) with an auto-generated `0600` key. Plaintext tokens are never written to disk and never exposed to the AI agent.
- **Strictly read-only**: No posting, uploading, deleting, or ad-spend modification code exists in this repository.
- **Loopback-enforced**: `social-mcp serve` refuses non-loopback binds (`0.0.0.0`) unless explicitly overridden, and includes built-in local self-signed HTTPS (`--https`) for Meta OAuth callbacks without needing ngrok or tunnels.
- **Full MCP Hop 2 Auth**: Supports **Stdio** (zero open ports — recommended for local use), **Streamable HTTP (`/mcp`)**, **SSE (`/sse`)**, **OAuth 2.0 with PKCE (S256) + Dynamic Client Registration (DCR)**, and **Static Bearer API Keys**.

---

## Table of Contents

1. [5-Minute Quickstart (Try Instantly in Demo Mode)](#1-5-minute-quickstart-try-instantly-in-demo-mode)
2. [Connect to Your AI Agent (Antigravity, Claude Desktop, Claude Code, Cursor)](#2-connect-to-your-ai-agent)
3. [Connect Your Real Accounts (Step-by-Step OAuth Setup)](#3-connect-your-real-accounts-step-by-step)
   - [YouTube (Google Cloud Console — Free)](#a-youtube-google-cloud-console--free-no-app-verification-needed)
   - [Instagram & Facebook (Linked 1-Click, Standalone IG, or Standalone FB)](#b-instagram--facebook--pick-the-path-matching-your-setup)
4. [Multi-Brand / Multi-Account Silos (`--profile`)](#4-multi-brand--multi-account-silos---profile)
5. [Built-in AI Growth Strategist Skill (`channel-insights`)](#5-built-in-ai-growth-strategist-skill-channel-insights)
6. [MCP Tools & Prompts Reference](#6-mcp-tools--prompts-reference)
7. [Troubleshooting & FAQ](#7-troubleshooting--faq)
8. [Running Tests](#8-running-tests)

---

## 1. 5-Minute Quickstart (Try Instantly in Demo Mode)

Works out of the box on **Python 3.9+** (macOS, Linux, Windows/WSL).

```bash
git clone https://github.com/Akshay210891/social-analytics-mcp.git
cd social-analytics-mcp

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip setuptools wheel
pip install -e ".[dev]"

cp .env.example .env
```

`SOCIAL_MCP_DEMO_MODE=true` is enabled by default in `.env.example`, so you can immediately connect your AI agent and test all 8 tools with realistic synthetic YouTube, Instagram, and Facebook analytics before setting up Google/Meta OAuth credentials.

Verify everything works locally:
```bash
pytest -v
social-mcp status
```

---

## 2. Connect to Your AI Agent

> **How it runs day-to-day:** When connected via **Stdio**, you **never need to run a background server in a terminal**. Your AI client automatically starts and manages `social-mcp stdio` on demand with zero open ports. You only run `social-mcp serve` once for ~60 seconds when linking a new social account in your browser.

### Option A: Google Antigravity (One-Command Auto-Install)

```bash
# Safely merges social-analytics into ~/.gemini/config/mcp_config.json (preserves existing servers)
social-mcp mcp-config --profile default --install-antigravity

# Optional: Install the global channel-insights strategist skill
social-mcp install-skill
```

Refresh MCP servers in Antigravity (**`...` → MCP Servers → Refresh**) or open a new chat and type `/channel-insights`!

### Option B: Claude Desktop

Add this to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "social-analytics": {
      "command": "/path/to/social-analytics-mcp/.venv/bin/social-mcp",
      "args": ["stdio", "--profile", "default"],
      "env": {
        "SOCIAL_MCP_DATA_DIR": "/path/to/social-analytics-mcp/data",
        "SOCIAL_MCP_DEMO_MODE": "true"
      }
    }
  }
}
```

### Option C: Claude Code CLI

```bash
claude mcp add social-analytics -- /path/to/social-analytics-mcp/.venv/bin/social-mcp stdio --profile default
```

### Option D: Cursor / Windsurf / Any MCP Client

Paste the same `mcpServers` block from Option B into Cursor's `.cursor/mcp.json` (or `~/.cursor/mcp.json`), or connect over **Streamable HTTP / SSE** with OAuth 2.0 PKCE + DCR or a static Bearer key:

```bash
social-mcp create-api-key --name "My MCP Client"
social-mcp serve
# Streamable HTTP: http://127.0.0.1:8765/mcp   (Header: Authorization: Bearer <token>)
# Legacy SSE:      http://127.0.0.1:8765/sse?api_key=<token>
# OAuth Discovery: http://127.0.0.1:8765/.well-known/oauth-authorization-server
```

---

## 3. Connect Your Real Accounts (Step-by-Step)

You only set up your Google Cloud / Meta Developer app **once** — the same `.env` works across unlimited channels and silos.

### A. YouTube (Google Cloud Console — Free, No App Verification Needed)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a project (e.g., `Local-YT-Analytics`).
2. Enable two APIs under **APIs & Services → Library**:
   - **YouTube Data API v3**
   - **YouTube Analytics API**
3. Configure **Google Auth Platform** (or **OAuth consent screen**):
   - Choose **External**, fill in App Name & email, and keep status in **Testing** *(do not click Publish — Testing mode works permanently for up to 100 test users with zero Google review!)*.
   - Under **Audience → Test users**, click **+ Add users** and add the Gmail address(es) that own/manage your YouTube channel(s).
4. Create credentials under **Clients → Create Client** (Web application):
   - Add **Authorized redirect URI**:
     ```
     http://127.0.0.1:8765/onboard/callback/google
     ```
   - Copy **Client ID** and **Client Secret** into `.env`:
     ```env
     GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
     GOOGLE_CLIENT_SECRET=your-client-secret
     SOCIAL_MCP_DEMO_MODE=false
     ```
   - *(Optional)* To read public YouTube comments without `youtube.force-ssl`, you can also create a plain Google Cloud **API Key** restricted to YouTube Data API v3 and set `YOUTUBE_API_KEY=...` in `.env`.
5. Run the 60-second onboarding UI:
   ```bash
   social-mcp serve --profile default
   ```
   Open **http://127.0.0.1:8765/onboard**, click **Connect YouTube (Google OAuth)**, pick your YouTube channel / Brand Account, confirm it shows **Active**, then press **`Ctrl + C`**.

---

### B. Instagram & Facebook — Pick the Path Matching Your Setup

| Your Setup | Which Button to Click on `/onboard` | Credentials Needed in `.env` |
| :--- | :--- | :--- |
| **Instagram IS linked to a Facebook Page** *(simplest — connects both in 1 click!)* | **Connect Facebook Page + Linked Instagram** | `META_APP_ID`, `META_APP_SECRET` |
| **Instagram is NOT linked to a Facebook Page** | **Connect Instagram Directly (No FB Page Needed)** | `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET` |
| **Facebook Page only (standalone)** | **Connect Facebook Page (Standalone)** | `META_APP_ID`, `META_APP_SECRET` |

---

#### Path 1: Facebook Page + Linked Instagram (Combined 1-Click Flow)

Use this if your Instagram Creator/Business account is already linked to your Facebook Page (**Instagram app → Edit profile → Page**):

1. Go to [developers.facebook.com](https://developers.facebook.com/) → **My Apps → Create App → Content management** → check **both**:
   - **Manage everything on your Page**
   - **Manage messaging & content on Instagram**
2. Under **Permissions and features**, click **`+ Add`** on these strictly read-only permissions:
   - `pages_show_list` *(already added)*, `pages_read_engagement`, `read_insights`
   - `instagram_basic`, `instagram_manage_insights`
3. Under **App settings → Basic**:
   - Add **`localhost`** to **App Domains** (and `https://localhost:8765/` under Website → Site URL if present).
   - Copy **App ID** and **App Secret** into `.env`:
     ```env
     META_APP_ID=your-meta-app-id
     META_APP_SECRET=your-meta-app-secret
     ```
4. Under **Facebook Login for Business → Settings**, add **Valid OAuth Redirect URI**:
   ```
   https://localhost:8765/onboard/callback/meta
   ```
5. Run onboarding with built-in local HTTPS:
   ```bash
   social-mcp serve --profile default --host localhost --https
   ```
   Open **https://localhost:8765/onboard** (click *Advanced → Proceed* once for the local self-signed cert), click **Connect Facebook Page + Linked Instagram**, select your Page & Instagram account, confirm **both** appear as **Active**, then press **`Ctrl + C`**.

---

#### Path 2: Facebook Page Only (Standalone, No Instagram Linked)

Follow the exact same steps as **Path 1**, except you only need `pages_show_list`, `pages_read_engagement`, and `read_insights` (skip `instagram_basic` / `instagram_manage_insights`), and click **Connect Facebook Page (Standalone)** on **https://localhost:8765/onboard**.

---

#### Path 3: Instagram Standalone — Meta Unified Login (No Facebook Page Required)

Works for any **Instagram Creator or Business** account **without** linking it to a Facebook Page (via Meta's *Instagram API with Unified login*):

1. Switch your Instagram account to **Creator** or **Business** in the Instagram app (**Settings → Account type and tools**, free).
2. In your Meta Developer App (with **Manage messaging & content on Instagram** added), open **Use cases → Customize → Instagram API → Permissions and features** and click **`+ Add`** on:
   - `instagram_basic` *(or `instagram_business_basic`)*
   - `instagram_manage_insights` *(or `instagram_business_manage_insights`)*
3. Open **Instagram API → API setup with Unified login** (attach a free Meta Business Portfolio if prompted):
   - Register your **Redirect URL** *(Meta requires a domain with a TLD — `localtest.me` resolves strictly to `127.0.0.1` on your own machine with zero external traffic!)*:
     ```
     https://localtest.me:8765/onboard/callback/instagram
     ```
   - Click **Create new configuration → Create from template**, then open **Facebook Login for Business (💼) → Configurations** in the left sidebar:
     - Copy the numeric **Configuration ID** (`META_IG_CONFIG_ID`).
     - Click **Edit** on that configuration and make sure **`instagram_manage_insights`** is checked alongside **`instagram_basic`** *(Meta's default template omits `instagram_manage_insights`, which is required for `views`, `reach`, `saves`, and `shares`)* → **Save**.
4. In the far-left sidebar, click **App settings (⚙️) → Basic** and copy your **App ID** and **App secret** into `.env` alongside your Configuration ID:
   ```env
   META_APP_ID=your-meta-app-id
   META_APP_SECRET=your-meta-app-secret
   META_IG_CONFIG_ID=your-unified-login-configuration-id
   ```
5. Under **App roles → Roles**, add your Instagram account(s) as **Instagram Testers** and accept the invite inside the Instagram app (**Settings → Website permissions → Apps and websites → Tester invites**).
6. Run onboarding with built-in local HTTPS (`--callback-host localtest.me`):
   ```bash
   social-mcp serve --profile default --https --callback-host localtest.me
   ```
   Open **https://localtest.me:8765/onboard** (click *Advanced → Proceed* once for the local self-signed cert), click **Connect Instagram (Meta Unified Login)**, confirm it shows **Active**, then press **`Ctrl + C`**.

---

## 4. Multi-Brand / Multi-Account Silos (`--profile`)

Manage multiple YouTube channels, faceless brands, or client workspaces with **zero cross-account data leakage**. Every `--profile` creates an independent directory with its own SQLite database and its own `0600` Fernet encryption key (`data/profiles/<silo>/vault.db` + `.vault.key`):

```bash
# 1. Connect each brand into its own isolated silo (same single .env works for all!)
social-mcp serve --profile brand-a
social-mcp serve --profile brand-b --host localhost --https

# 2. Register all silos in Antigravity (safely merges into ~/.gemini/config/mcp_config.json)
social-mcp mcp-config --profile brand-a --profile brand-b --install-antigravity

# 3. Pin each project workspace strictly to its own silo (writes .agents/rules/social-analytics-silo.md)
social-mcp init-project-rule --profile brand-a --project-dir /path/to/brand-a-project
social-mcp init-project-rule --profile brand-b --project-dir /path/to/brand-b-project

# 4. Inspect all silos and connected handles anytime
social-mcp profiles
```

---

## 5. Built-in AI Growth Strategist Skill (`channel-insights`)

This repository includes a ready-to-use agent skill at [`skills/channel-insights/SKILL.md`](./skills/channel-insights/SKILL.md) (plus creator metric benchmarks in [`references/benchmarks.md`](./skills/channel-insights/references/benchmarks.md)) with 4 structured playbooks:

1. **Weekly / Monthly Channel Audit** — Executive scorecard with period-over-period `%` deltas, top 3 wins, bottlenecks, and a 7-day content plan.
2. **Outlier & Format Postmortem** — Compares Shorts vs long-form and Reels vs Carousels using `vs_median_multiplier`.
3. **Comment-Driven Idea Miner** — Extracts recurring viewer questions & requests to propose 5 concrete next videos/posts with hooks.
4. **Drop-Off & Trend Diagnosis** — Correlates daily time-series dips with publish dates, retention, and traffic-source shifts.

Install globally for Antigravity in one command:
```bash
social-mcp install-skill
```

---

## 6. MCP Tools & Prompts Reference

### Read-Only MCP Tools (All annotated `readOnlyHint: true`)

| Tool | Description |
| :--- | :--- |
| `list_connected_accounts` | Lists connected YouTube channels, Instagram accounts, Facebook Pages, and token status |
| `get_channel_overview` | Cross-platform KPI snapshot + percentage deltas vs the previous period |
| `get_content_performance` | Per-video / Short / Reel / Carousel / Post metrics (views, reach, watch time, retention %, saves, shares, engagement rate, subs/1k views) |
| `get_top_and_bottom_performers` | Ranks recent content against each channel's median (`vs_median_multiplier`) to surface breakout winners & underperformers |
| `get_audience_insights` | Age/gender demographics, top countries/cities, YouTube traffic sources (Search, Browse, Suggested, Shorts), and peak posting windows |
| `get_trends_timeseries` | Daily time-series metrics to spot growth spikes, viral tails, and drop-offs |
| `get_comments_sample` | Recent audience comments across YouTube, Instagram, and Facebook to mine viewer questions & ideas |
| `get_data` | Universal flexible analytics query (`platform`, `metrics`, `dimensions`, `date_preset` / date range) |

### Built-in MCP Prompts
- `weekly_channel_audit`
- `outlier_postmortem`
- `content_idea_miner`

---

## 7. Troubleshooting & FAQ

- **Google `Error 403: access_denied` during login**: Add the Gmail address owning that YouTube channel under **Google Auth Platform → Audience → Test users**.
- **Google `redirect_uri_mismatch`**: Make sure the URI in Google Cloud matches the exact URL shown on `/onboard` (`http://127.0.0.1:8765/onboard/callback/google` when running without `--https`, or `https://localhost:8765/onboard/callback/google` when running with `--host localhost --https`).
- **Meta says *"HTTPS required"* or *"Can't load URL / App Domains"***: Add `localhost` to Meta **App settings → Basic → App Domains**, set Redirect URI to `https://localhost:8765/onboard/callback/meta`, and run `social-mcp serve --profile <silo> --host localhost --https`.
- **Meta blocks Business Portfolio creation ("Advertising Access is Restricted")**: Facebook Page Insights works without a Business Portfolio via `API setup with Facebook login`. For standalone Instagram Direct Login (`API setup with Unified login`), create the Meta Developer App under an unrestricted Facebook account and add your Instagram username as an **Instagram Tester**.
- **Connecting multiple Facebook Pages into separate silos under the same Facebook login (`Error 190`)**: Meta stores Page permissions per *(Facebook User + Meta App)*. When onboarding a second silo on Meta's checkbox screen, **keep ALL your Pages checked** so Meta doesn't revoke permission for your earlier silo — then simply click **Disconnect** next to the unrelated Page(s) on `/onboard` (which only removes them from that silo's local vault without revoking Meta access).
- **Different Gmail / Facebook / Instagram emails across projects?** Totally fine — one `.env` handles up to 100 Google Test Users and multiple Meta Testers. Each `--profile <silo>` stores its own tokens in its own encrypted vault.

---

## 8. Running Tests

```bash
source .venv/bin/activate
pytest -v
```

All tests run completely offline using isolated temporary vaults and `respx` HTTP mocks (covering AES encryption at rest, Hop 2 OAuth 2.0 PKCE + DCR + refresh rotation, YouTube/Instagram/Facebook upstream auto-refresh, multi-silo cryptographic isolation, Streamable HTTP, and Stdio transports).

---

## License

[MIT](./LICENSE) — free for personal and commercial use. Contributions welcome — see [CONTRIBUTING.md](./CONTRIBUTING.md).
