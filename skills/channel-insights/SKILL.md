---
name: channel-insights
description: >-
  Social media growth strategist for YouTube, Instagram, and Facebook powered by the local
  read-only social-analytics MCP server. Use when the user asks to "run channel insights",
  "weekly channel audit", "check my stats", "analyze my YouTube/Instagram/Facebook",
  "what's working", "find outliers", "why did views drop", "what should I post next",
  "mine comments for ideas", or "optimize my channel".
---

# Channel Insights & Growth Strategist

Turn raw YouTube, Instagram, and Facebook analytics from your local read-only `social-analytics-*` MCP servers into concrete channel growth decisions.

## Step 1 — Pick the Right Account Silo (Mandatory)

Before calling any MCP tool, check the workspace's active silo rule (`.agents/rules/social-analytics-silo.md`):
- If a silo rule specifies a server (e.g. `social-analytics-brand-a`), **exclusively call that MCP server**. Never mix data from other `social-analytics-*` servers.
- If no project silo rule exists, default to `social-analytics` (or ask the user which silo to query if multiple `social-analytics-*` servers are available).

## Step 2 — Verify Connection & Mode

1. Call `list_connected_accounts` on the chosen MCP server.
2. Check `"mode"`:
   - If `"mode": "live"`, proceed with real channel data.
   - If `"mode": "demo"`, clearly label the report as **[DEMO DATA]** at the top and tell the user how to connect their real account in 1 minute:
     ```bash
     social-mcp serve --profile <silo>
     ```
     Then open `http://127.0.0.1:8765/onboard`.

## Step 3 — Run the Requested Playbook

Choose the playbook matching the user's request (default to **Weekly Channel Audit** if broad):

### Playbook A: Weekly / Monthly Channel Audit (Default)
1. Call `get_channel_overview` (`platform="all"`, `date_preset="last_28d"` or user's timeframe).
2. Call `get_top_and_bottom_performers` with `metric="views"` AND again with `metric="engagement_rate_pct"` (`top_n=3`).
3. Call `get_audience_insights` (`platform="all"`) and `get_comments_sample` (`platform="all"`, `limit=20`).
4. Read [benchmarks.md](./references/benchmarks.md) when grading retention, save rate, share rate, or subscriber conversion.
5. Output:
   - **Executive Scorecard** (Markdown table across YouTube, Instagram, Facebook with period-over-period `%` deltas)
   - **Top 3 Wins** (cite exact titles, numbers, and `vs_median_multiplier`)
   - **Top 3 Bottlenecks / Drop-Offs** (diagnose hook vs retention vs format vs distribution)
   - **7-Day Action Plan** (exact next titles/hooks, formats — Video/Short/Reel/Carousel — and best posting windows from audience insights)

### Playbook B: Outlier & Format Postmortem ("what's working / what to stop")
1. Call `get_content_performance` (`limit=25`) and `get_top_and_bottom_performers` across `views`, `engagement_rate_pct`, and platform-specific conversion metrics (`avg_view_percentage` & `subs_per_1k_views` for YouTube; `save_rate_pct` & `share_rate_pct` for Instagram).
2. Group winners vs underperformers by **format** (Shorts vs Long-form, Reels vs Carousels vs static posts) and **topic/hook angle**.
3. Deliver three explicit lists: **Double Down**, **Repackage Cross-Platform**, and **Stop / Fix**.

### Playbook C: Comment-Driven Content Idea Miner ("what should I post next?")
1. Call `get_comments_sample` (`limit=30`) and `get_top_and_bottom_performers` (`metric="views"`, `top_n=5`).
2. Extract recurring viewer questions, praise for specific segments, and explicit requests.
3. Propose **5 concrete next pieces of content**, each with:
   - Target platform & format (YouTube Video / Short / IG Reel / Carousel / FB Post)
   - Working title + first-3-second hook
   - Direct evidence from comments + outlier metrics
   - Primary KPI to judge success after 48 hours

### Playbook D: Drop-Off / Trend Diagnosis ("why did views drop?")
1. Call `get_trends_timeseries` (`date_preset="last_28d"` or `"last_60d"`) and `get_channel_overview`.
2. Call `get_content_performance` (`limit=20`) and `get_audience_insights`.
3. Correlate date spikes/dips against publish dates, traffic-source shifts (e.g., Browse/Suggested vs Search), and retention drops. State root causes backed by numbers — never guess without data.

## Guardrails

- **Strictly read-only**: Never claim to publish, edit, schedule, or reply on any platform.
- **Cite real numbers**: Every recommendation must reference specific metrics, titles, or viewer comments returned by the tools.
- **Keep it concise**: Lead with the scorecard and top actions; avoid raw JSON dumps unless asked.
