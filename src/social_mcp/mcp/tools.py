"""MCP Tools and Prompts designed for AI agents to analyze and grow creator channels."""

from __future__ import annotations

from typing import Any, Dict, List

from social_mcp.connectors.router import AnalyticsRouter

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "list_connected_accounts",
        "description": (
            "List all connected YouTube channels, Instagram Business/Creator accounts, and Facebook Pages "
            "stored in the local encrypted vault (or active demo accounts), including read-only token health."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                    "description": "Filter by platform or 'all'.",
                }
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_channel_overview",
        "description": (
            "Get cross-platform KPI snapshots (subscribers/followers, views/reach, watch time, retention, "
            "engagement rate, net audience growth) AND percentage deltas vs the previous period."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                },
                "account_id": {
                    "type": "string",
                    "description": "Optional specific account ID from list_connected_accounts.",
                },
                "date_preset": {
                    "type": "string",
                    "enum": ["last_7d", "last_14d", "last_28d", "last_30d", "last_60d", "last_90d"],
                    "default": "last_28d",
                },
                "start_date": {"type": "string", "description": "Optional YYYY-MM-DD start date (overrides date_preset)."},
                "end_date": {"type": "string", "description": "Optional YYYY-MM-DD end date (overrides date_preset)."},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_content_performance",
        "description": (
            "Fetch per-video, per-Short, per-Reel, per-Carousel, and per-Post performance metrics including "
            "views, reach, watch time, retention percentage, likes, comments, shares, saves, save rate, "
            "engagement rate, and subscribers gained per 1,000 views."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                },
                "account_id": {"type": "string"},
                "date_preset": {
                    "type": "string",
                    "enum": ["last_7d", "last_14d", "last_28d", "last_30d", "last_60d", "last_90d"],
                    "default": "last_28d",
                },
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 15},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_top_and_bottom_performers",
        "description": (
            "Rank recent content against each platform's median to identify high-performing outliers "
            "(what to double down on) and bottom performers (what formats/topics to stop or rework)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                },
                "account_id": {"type": "string"},
                "metric": {
                    "type": "string",
                    "default": "engagement_rate_pct",
                    "description": (
                        "Metric to rank by, e.g. 'views', 'reach', 'engagement_rate_pct', "
                        "'avg_view_percentage', 'subs_per_1k_views', 'save_rate_pct', 'share_rate_pct'."
                    ),
                },
                "date_preset": {
                    "type": "string",
                    "enum": ["last_7d", "last_14d", "last_28d", "last_30d", "last_60d", "last_90d"],
                    "default": "last_28d",
                },
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
                "top_n": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_audience_insights",
        "description": (
            "Get audience demographics (age/gender), top countries/cities, YouTube traffic sources "
            "(Search, Suggested, Browse, Shorts, External), and peak posting windows."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                },
                "account_id": {"type": "string"},
                "date_preset": {
                    "type": "string",
                    "enum": ["last_7d", "last_14d", "last_28d", "last_30d", "last_60d", "last_90d"],
                    "default": "last_28d",
                },
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_trends_timeseries",
        "description": (
            "Fetch daily time-series metrics (views, watch time, retention, reach, follower growth, engagements) "
            "to spot viral spikes, posting cadence effects, or drop-offs over time."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                },
                "account_id": {"type": "string"},
                "date_preset": {
                    "type": "string",
                    "enum": ["last_7d", "last_14d", "last_28d", "last_30d", "last_60d", "last_90d"],
                    "default": "last_28d",
                },
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_comments_sample",
        "description": (
            "Retrieve recent top audience comments across YouTube, Instagram, and Facebook (or for a specific "
            "content_id) so the agent can mine viewer questions, objections, and high-demand content ideas."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["all", "youtube", "instagram", "facebook"],
                    "default": "all",
                },
                "account_id": {"type": "string"},
                "content_id": {"type": "string", "description": "Optional specific video/post/media ID."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_data",
        "description": (
            "Windsor.ai-style flexible analytics query for ad-hoc metrics and dimensions on a specific platform "
            "(youtube, instagram, or facebook). Use for custom slices not covered by the specialized tools."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["youtube", "instagram", "facebook"],
                    "description": "Target platform.",
                },
                "metrics": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "List of platform metric names (e.g., ['views', 'estimatedMinutesWatched'] or ['reach']).",
                },
                "dimensions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional dimensions (e.g., ['day'], ['video'], ['country']).",
                },
                "date_preset": {
                    "type": "string",
                    "enum": ["last_7d", "last_14d", "last_28d", "last_30d", "last_60d", "last_90d"],
                    "default": "last_28d",
                },
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
                "account_id": {"type": "string"},
                "filters": {"type": "string"},
                "sort": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
            },
            "required": ["platform", "metrics"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
]


PROMPT_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "weekly_channel_audit",
        "description": "Run a comprehensive cross-platform growth audit across YouTube, Instagram, and Facebook with concrete next-week actions.",
        "arguments": [
            {
                "name": "date_preset",
                "description": "Lookback window (e.g., last_7d, last_28d). Defaults to last_28d.",
                "required": False,
            }
        ],
    },
    {
        "name": "outlier_postmortem",
        "description": "Analyze top vs bottom performing videos/Reels/posts to uncover winning hooks, formats, and retention patterns.",
        "arguments": [
            {
                "name": "platform",
                "description": "Target platform: all, youtube, instagram, or facebook.",
                "required": False,
            }
        ],
    },
    {
        "name": "content_idea_miner",
        "description": "Mine audience comments + top-performing topics to propose 5 high-conviction next videos/Reels/carousels.",
        "arguments": [
            {
                "name": "platform",
                "description": "Target platform: all, youtube, instagram, or facebook.",
                "required": False,
            }
        ],
    },
]


def render_prompt(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    date_preset = arguments.get("date_preset", "last_28d")
    platform = arguments.get("platform", "all")

    if name == "weekly_channel_audit":
        text = (
            f"Perform a structured growth audit of my social channels ({date_preset}) using the connected MCP tools:\n"
            f"1. Call `get_channel_overview` (date_preset='{date_preset}') to inspect cross-platform KPIs and period-over-period deltas.\n"
            f"2. Call `get_top_and_bottom_performers` (metric='views' and metric='engagement_rate_pct') to find statistical outliers.\n"
            f"3. Call `get_audience_insights` and `get_comments_sample` to identify who is watching and what they are asking for.\n"
            "Synthesize the findings into:\n"
            "- Executive Scorecard (table across YouTube, Instagram, Facebook)\n"
            "- Top 3 Wins (backed by exact numbers and vs-median multipliers)\n"
            "- Top 3 Bottlenecks / Drop-offs\n"
            "- Actionable 7-Day Content & Distribution Plan (specific titles, formats, and posting windows)."
        )
        return {
            "description": "Cross-platform creator channel growth audit",
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }

    if name == "outlier_postmortem":
        text = (
            f"Run an outlier postmortem for platform='{platform}':\n"
            f"1. Call `get_top_and_bottom_performers` on platform='{platform}' by 'views', 'engagement_rate_pct', and (if YouTube) 'avg_view_percentage'.\n"
            "2. Compare titles, content formats (Shorts vs long-form, Reels vs Carousels vs static posts), and conversion metrics (subs_per_1k_views, save_rate_pct, share_rate_pct).\n"
            "3. Deliver concrete rules on what to double down on, what to repackage across platforms, and what to stop producing."
        )
        return {
            "description": "Outlier content postmortem",
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }

    if name == "content_idea_miner":
        text = (
            f"Mine audience demand for platform='{platform}':\n"
            f"1. Call `get_comments_sample` (platform='{platform}') and `get_top_and_bottom_performers` (platform='{platform}').\n"
            "2. Extract recurring viewer questions, praise for specific segments/formats, and content requests.\n"
            "3. Propose 5 concrete content ideas with: target platform, format (Video/Short/Reel/Carousel), working title/hook, why the data supports it, and the primary KPI to track."
        )
        return {
            "description": "Audience-driven content idea generator",
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }

    raise KeyError(f"Unknown prompt: {name}")


async def execute_tool(
    router: AnalyticsRouter,
    tool_name: str,
    arguments: Dict[str, Any],
    user_id: str,
) -> Dict[str, Any]:
    """Dispatch an MCP tool invocation to AnalyticsRouter."""
    args = arguments or {}

    if tool_name == "list_connected_accounts":
        return router.list_connected_accounts(user_id=user_id, platform=args.get("platform", "all"))

    if tool_name == "get_channel_overview":
        return await router.get_channel_overview(
            user_id=user_id,
            platform=args.get("platform", "all"),
            account_id=args.get("account_id"),
            date_preset=args.get("date_preset", "last_28d"),
            start_date=args.get("start_date"),
            end_date=args.get("end_date"),
        )

    if tool_name == "get_content_performance":
        return await router.get_content_performance(
            user_id=user_id,
            platform=args.get("platform", "all"),
            account_id=args.get("account_id"),
            date_preset=args.get("date_preset", "last_28d"),
            start_date=args.get("start_date"),
            end_date=args.get("end_date"),
            limit=int(args.get("limit", 15)),
        )

    if tool_name == "get_top_and_bottom_performers":
        return await router.get_top_and_bottom_performers(
            user_id=user_id,
            platform=args.get("platform", "all"),
            account_id=args.get("account_id"),
            metric=args.get("metric", "engagement_rate_pct"),
            date_preset=args.get("date_preset", "last_28d"),
            start_date=args.get("start_date"),
            end_date=args.get("end_date"),
            top_n=int(args.get("top_n", 3)),
        )

    if tool_name == "get_audience_insights":
        return await router.get_audience_insights(
            user_id=user_id,
            platform=args.get("platform", "all"),
            account_id=args.get("account_id"),
            date_preset=args.get("date_preset", "last_28d"),
            start_date=args.get("start_date"),
            end_date=args.get("end_date"),
        )

    if tool_name == "get_trends_timeseries":
        return await router.get_trends_timeseries(
            user_id=user_id,
            platform=args.get("platform", "all"),
            account_id=args.get("account_id"),
            date_preset=args.get("date_preset", "last_28d"),
            start_date=args.get("start_date"),
            end_date=args.get("end_date"),
        )

    if tool_name == "get_comments_sample":
        return await router.get_comments_sample(
            user_id=user_id,
            platform=args.get("platform", "all"),
            account_id=args.get("account_id"),
            content_id=args.get("content_id"),
            limit=int(args.get("limit", 20)),
        )

    if tool_name == "get_data":
        return await router.get_data(
            user_id=user_id,
            platform=args["platform"],
            metrics=args["metrics"],
            dimensions=args.get("dimensions"),
            date_preset=args.get("date_preset", "last_28d"),
            start_date=args.get("start_date"),
            end_date=args.get("end_date"),
            account_id=args.get("account_id"),
            filters=args.get("filters"),
            sort=args.get("sort"),
            limit=int(args.get("limit", 50)),
        )

    raise KeyError(f"Unknown tool: {tool_name}")
