"""Realistic synthetic multi-platform analytics dataset for local testing (DEMO_MODE=true)."""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any, Dict, List, Optional

from social_mcp.connectors.base import DateRange, safe_rate

DEMO_ACCOUNTS: List[Dict[str, Any]] = [
    {
        "id": "demo:youtube:UC_DEMO_CREATOR_01",
        "platform": "youtube",
        "external_id": "UC_DEMO_CREATOR_01",
        "handle": "@buildwithagents",
        "display_name": "Build With Agents (Demo)",
        "scopes": [
            "https://www.googleapis.com/auth/youtube.readonly",
            "https://www.googleapis.com/auth/yt-analytics.readonly",
        ],
        "token_status": "demo_mode",
        "has_refresh_token": True,
        "metadata": {"subscriber_count": 48200, "video_count": 142, "view_count": 4120500, "is_demo": True},
    },
    {
        "id": "demo:instagram:17841400000000001",
        "platform": "instagram",
        "external_id": "17841400000000001",
        "handle": "@buildwithagents",
        "display_name": "Build With Agents IG (Demo)",
        "scopes": ["instagram_basic", "instagram_manage_insights", "pages_show_list", "read_insights"],
        "token_status": "demo_mode",
        "has_refresh_token": True,
        "metadata": {"followers_count": 31400, "media_count": 218, "is_demo": True},
    },
    {
        "id": "demo:facebook:100089000000001",
        "platform": "facebook",
        "external_id": "100089000000001",
        "handle": "@BuildWithAgentsPage",
        "display_name": "Build With Agents Page (Demo)",
        "scopes": ["pages_show_list", "pages_read_engagement", "read_insights"],
        "token_status": "demo_mode",
        "has_refresh_token": True,
        "metadata": {"followers_count": 19850, "fan_count": 18200, "is_demo": True},
    },
]


class DemoConnector:
    """Provides realistic YouTube, Instagram, and Facebook analytics for zero-setup testing."""

    def list_accounts(self, platform: Optional[str] = None) -> List[Dict[str, Any]]:
        if platform:
            return [a for a in DEMO_ACCOUNTS if a["platform"] == platform]
        return list(DEMO_ACCOUNTS)

    def get_channel_overview(self, platform: str, date_range: DateRange) -> Dict[str, Any]:
        scale = date_range.days / 28.0
        if platform == "youtube":
            views = int(284500 * scale)
            likes = int(14920 * scale)
            comments = int(1640 * scale)
            shares = int(3180 * scale)
            return {
                "platform": "youtube",
                "account_id": "demo:youtube:UC_DEMO_CREATOR_01",
                "handle": "@buildwithagents",
                "display_name": "Build With Agents (Demo)",
                "demo_mode": True,
                "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso, "days": date_range.days},
                "lifetime": {"subscribers": 48200, "total_views": 4120500, "total_videos": 142},
                "period_metrics": {
                    "views": views,
                    "watch_time_hours": round(21450.0 * scale, 2),
                    "avg_view_duration_sec": 342.4,
                    "avg_view_percentage": 54.8,
                    "likes": likes,
                    "comments": comments,
                    "shares": shares,
                    "engagement_rate_pct": safe_rate(likes + comments + shares, views),
                    "subscribers_gained": int(3120 * scale),
                    "subscribers_lost": int(410 * scale),
                    "net_subscribers": int(2710 * scale),
                },
                "deltas_vs_previous_period_pct": {
                    "views": 18.4,
                    "watch_time_hours": 22.1,
                    "net_subscribers": 31.5,
                    "avg_view_percentage": 4.2,
                },
            }

        if platform == "instagram":
            reach = int(196000 * scale)
            interactions = int(16420 * scale)
            return {
                "platform": "instagram",
                "account_id": "demo:instagram:17841400000000001",
                "handle": "@buildwithagents",
                "display_name": "Build With Agents IG (Demo)",
                "demo_mode": True,
                "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso, "days": date_range.days},
                "lifetime": {"followers": 31400, "following": 412, "total_posts": 218},
                "period_metrics": {
                    "reach": reach,
                    "accounts_engaged": int(11850 * scale),
                    "total_interactions": interactions,
                    "engagement_rate_by_reach_pct": safe_rate(interactions, reach),
                    "profile_views": int(18400 * scale),
                    "website_clicks": int(2310 * scale),
                    "net_follows": int(1420 * scale),
                },
                "deltas_vs_previous_period_pct": {
                    "reach": 12.6,
                    "total_interactions": 19.3,
                    "accounts_engaged": 15.1,
                    "profile_views": 8.7,
                },
            }

        if platform == "facebook":
            reach = int(94200 * scale)
            engagements = int(5180 * scale)
            return {
                "platform": "facebook",
                "account_id": "demo:facebook:100089000000001",
                "handle": "@BuildWithAgentsPage",
                "display_name": "Build With Agents Page (Demo)",
                "demo_mode": True,
                "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso, "days": date_range.days},
                "lifetime": {"followers": 19850, "page_likes": 18200},
                "period_metrics": {
                    "reach": reach,
                    "post_engagements": engagements,
                    "engagement_rate_pct": safe_rate(engagements, reach),
                    "page_views": int(6240 * scale),
                    "video_views": int(41800 * scale),
                    "new_follows": int(510 * scale),
                },
                "deltas_vs_previous_period_pct": {
                    "reach": -4.2,
                    "post_engagements": 6.8,
                    "video_views": 11.4,
                },
            }

        raise ValueError(f"Unsupported demo platform: {platform}")

    def get_content_performance(
        self,
        platform: str,
        date_range: DateRange,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        end = date_range.end_date
        if platform == "youtube":
            raw = [
                ("yt_01", "video", "I Built a Local MCP Server for Social Analytics in 20 Minutes", 2, 742, 84500, 62.4, 4920, 412, 1180, 1290),
                ("yt_02", "video", "Why Most AI Agent Workflows Fail in Production (3 Architecture Fixes)", 6, 890, 61200, 58.1, 3410, 318, 720, 810),
                ("yt_03", "short", "Stop Leaking API Keys in Local AI Tools #coding #ai", 9, 48, 52800, 89.5, 3190, 145, 640, 420),
                ("yt_04", "video", "Claude vs Gemini for Coding Agents: 30-Day Real Benchmark", 13, 1120, 39400, 51.2, 1980, 390, 410, 340),
                ("yt_05", "video", "Weekly AI News Roundup #44", 17, 680, 11200, 36.4, 420, 58, 42, 48),
                ("yt_06", "short", "3 Terminal Aliases Every Python Dev Needs", 21, 52, 24900, 78.2, 1120, 64, 190, 130),
                ("yt_07", "video", "Unboxing My New Desk Mic & Audio Chain Tour", 24, 540, 7800, 32.1, 310, 41, 18, 22),
            ]
            items = []
            for cid, ctype, title, days_ago, dur, views, ret, likes, comms, shares, subs in raw[:limit]:
                pub = (end - timedelta(days=days_ago)).isoformat() + "T16:00:00Z"
                watch_hours = round((views * dur * (ret / 100.0)) / 3600.0, 2)
                items.append(
                    {
                        "platform": "youtube",
                        "account_id": "demo:youtube:UC_DEMO_CREATOR_01",
                        "content_id": cid,
                        "content_type": ctype,
                        "title": title,
                        "published_at": pub,
                        "duration_sec": dur,
                        "permalink": f"https://www.youtube.com/watch?v={cid}",
                        "metrics": {
                            "views": views,
                            "watch_time_hours": watch_hours,
                            "avg_view_duration_sec": round(dur * (ret / 100.0), 1),
                            "avg_view_percentage": ret,
                            "likes": likes,
                            "comments": comms,
                            "shares": shares,
                            "engagement_rate_pct": safe_rate(likes + comms + shares, views),
                            "subscribers_gained": subs,
                            "net_subscribers": int(subs * 0.92),
                            "subs_per_1k_views": round((subs / views) * 1000.0, 2),
                        },
                    }
                )
            return items

        if platform == "instagram":
            raw_ig = [
                ("ig_01", "reels", "How Two-Hop OAuth Keeps Your Local AI Agent Safe (Visual Breakdown)", 3, 68400, 54200, 4120, 285, 2940, 1680),
                ("ig_02", "carousel_album", "5 Metrics That Actually Grow a Creator Channel (Swipe ->)", 7, 41200, 36900, 2890, 194, 3420, 910),
                ("ig_03", "reels", "POV: Your AI Agent Audits Your Last 30 Posts Automatically", 11, 52100, 44800, 3180, 241, 1850, 1290),
                ("ig_04", "carousel_album", "My Local Python Stack for AI Automation in 2026", 15, 29400, 25800, 1620, 112, 2110, 420),
                ("ig_05", "feed", "Behind the scenes filming today's episode!", 19, 9800, 8900, 410, 28, 45, 19),
                ("ig_06", "reels", "Quick tip: check save rate before views on Reels", 23, 27600, 23400, 1490, 96, 1340, 520),
            ]
            items = []
            for cid, ctype, title, days_ago, views, reach, likes, comms, saves, shares in raw_ig[:limit]:
                pub = (end - timedelta(days=days_ago)).isoformat() + "T17:30:00Z"
                interactions = likes + comms + saves + shares
                items.append(
                    {
                        "platform": "instagram",
                        "account_id": "demo:instagram:17841400000000001",
                        "content_id": cid,
                        "content_type": ctype,
                        "title": title,
                        "published_at": pub,
                        "permalink": f"https://www.instagram.com/p/{cid}/",
                        "metrics": {
                            "views": views,
                            "reach": reach,
                            "likes": likes,
                            "comments": comms,
                            "saves": saves,
                            "shares": shares,
                            "total_interactions": interactions,
                            "engagement_rate_pct": safe_rate(interactions, reach),
                            "save_rate_pct": safe_rate(saves, reach),
                            "share_rate_pct": safe_rate(shares, reach),
                        },
                    }
                )
            return items

        if platform == "facebook":
            raw_fb = [
                ("fb_01", "post", "Full diagram: how our local MCP server connects Claude & Antigravity to analytics", 4, 28400, 1420, 188, 392, 910),
                ("fb_02", "post", "Question for creators: which metric do you check first after publishing?", 9, 19600, 890, 264, 140, 320),
                ("fb_03", "post", "New video drop: 3 Architecture Fixes for AI Agents", 14, 16200, 610, 72, 118, 540),
                ("fb_04", "post", "Link to our weekly newsletter #44", 18, 6400, 145, 19, 22, 180),
                ("fb_05", "post", "Live Q&A replay: building local-first developer tools", 22, 23600, 1120, 148, 210, 690),
            ]
            items = []
            for cid, ctype, title, days_ago, reach, reactions, comms, shares, clicks in raw_fb[:limit]:
                pub = (end - timedelta(days=days_ago)).isoformat() + "T15:00:00Z"
                eng = reactions + comms + shares + clicks
                items.append(
                    {
                        "platform": "facebook",
                        "account_id": "demo:facebook:100089000000001",
                        "content_id": cid,
                        "content_type": ctype,
                        "title": title,
                        "published_at": pub,
                        "permalink": f"https://www.facebook.com/BuildWithAgentsPage/posts/{cid}",
                        "metrics": {
                            "reach": reach,
                            "views": reach,
                            "reactions": reactions,
                            "comments": comms,
                            "shares": shares,
                            "clicks": clicks,
                            "total_engagements": eng,
                            "engagement_rate_pct": safe_rate(eng, reach),
                            "share_rate_pct": safe_rate(shares, reach),
                        },
                    }
                )
            return items

        return []

    def get_audience_insights(self, platform: str, date_range: DateRange) -> Dict[str, Any]:
        if platform == "youtube":
            return {
                "platform": "youtube",
                "account_id": "demo:youtube:UC_DEMO_CREATOR_01",
                "handle": "@buildwithagents",
                "demo_mode": True,
                "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso},
                "traffic_sources": [
                    {"insightTrafficSourceType": "SUBSCRIBER", "views": 98200, "estimatedMinutesWatched": 512000},
                    {"insightTrafficSourceType": "RELATED_VIDEO", "views": 82400, "estimatedMinutesWatched": 421000},
                    {"insightTrafficSourceType": "YT_SEARCH", "views": 54100, "estimatedMinutesWatched": 265000},
                    {"insightTrafficSourceType": "SHORTS", "views": 38900, "estimatedMinutesWatched": 41200},
                    {"insightTrafficSourceType": "EXT_URL", "views": 10900, "estimatedMinutesWatched": 47800},
                ],
                "demographics": [
                    {"ageGroup": "age25-34", "gender": "male", "viewerPercentage": 38.4},
                    {"ageGroup": "age25-34", "gender": "female", "viewerPercentage": 14.2},
                    {"ageGroup": "age18-24", "gender": "male", "viewerPercentage": 19.6},
                    {"ageGroup": "age35-44", "gender": "male", "viewerPercentage": 15.1},
                    {"ageGroup": "age35-44", "gender": "female", "viewerPercentage": 6.8},
                    {"ageGroup": "age18-24", "gender": "female", "viewerPercentage": 5.9},
                ],
                "top_countries": [
                    {"country": "US", "views": 112400, "averageViewPercentage": 57.2},
                    {"country": "IN", "views": 54200, "averageViewPercentage": 51.4},
                    {"country": "GB", "views": 29800, "averageViewPercentage": 58.9},
                    {"country": "DE", "views": 21400, "averageViewPercentage": 56.1},
                    {"country": "CA", "views": 18900, "averageViewPercentage": 55.8},
                ],
                "best_posting_windows_utc": ["Tue 15:00-17:00", "Thu 15:00-17:00", "Sat 14:00-16:00"],
            }

        if platform == "instagram":
            return {
                "platform": "instagram",
                "account_id": "demo:instagram:17841400000000001",
                "handle": "@buildwithagents",
                "demo_mode": True,
                "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso},
                "demographics_age_gender": [
                    {"age_range": "25-34", "pct": 47.5},
                    {"age_range": "18-24", "pct": 28.2},
                    {"age_range": "35-44", "pct": 16.4},
                    {"age_range": "45+", "pct": 7.9},
                ],
                "top_countries": [
                    {"country": "US", "pct": 36.2},
                    {"country": "IN", "pct": 21.8},
                    {"country": "GB", "pct": 10.4},
                    {"country": "CA", "pct": 6.9},
                ],
                "peak_active_hours_utc": ["16:00", "17:00", "18:00", "23:00"],
            }

        return {
            "platform": "facebook",
            "account_id": "demo:facebook:100089000000001",
            "handle": "@BuildWithAgentsPage",
            "demo_mode": True,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso},
            "top_countries": [
                {"country": "US", "fans": 7800},
                {"country": "IN", "fans": 4200},
                {"country": "GB", "fans": 2150},
                {"country": "AU", "fans": 1240},
            ],
            "peak_active_hours_utc": ["14:00", "15:00", "19:00"],
        }

    def get_trends_timeseries(self, platform: str, date_range: DateRange) -> Dict[str, Any]:
        series: List[Dict[str, Any]] = []
        for idx in range(date_range.days):
            day = (date_range.start_date + timedelta(days=idx)).isoformat()
            wave = 1.0 + 0.25 * math.sin(idx * 0.7) + (0.45 if idx % 7 in (2, 5) else 0.0)
            if platform == "youtube":
                views = int(8400 * wave)
                series.append(
                    {
                        "date": day,
                        "views": views,
                        "watch_time_hours": round(views * 0.075, 2),
                        "avg_view_percentage": round(52.0 + 4.0 * math.cos(idx * 0.5), 1),
                        "net_subscribers": int(85 * wave),
                    }
                )
            elif platform == "instagram":
                reach = int(5800 * wave)
                series.append(
                    {
                        "date": day,
                        "reach": reach,
                        "follower_count": int(42 * wave),
                        "interactions": int(reach * 0.084),
                    }
                )
            else:
                reach = int(2900 * wave)
                series.append(
                    {
                        "date": day,
                        "page_impressions_unique": reach,
                        "page_post_engagements": int(reach * 0.055),
                        "page_video_views": int(reach * 0.44),
                    }
                )
        return {
            "platform": platform,
            "account_id": f"demo:{platform}",
            "demo_mode": True,
            "granularity": "day",
            "series": series,
        }

    def get_comments_sample(
        self,
        platform: str,
        content_id: Optional[str] = None,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        samples = [
            {
                "platform": "youtube",
                "content_id": "yt_01",
                "author": "DevOpsDan",
                "text": "Can you make a follow-up showing how to automate weekly thumbnail A/B test audits using these metrics?",
                "like_count": 84,
                "published_at": "2026-12-26T18:10:00Z",
            },
            {
                "platform": "youtube",
                "content_id": "yt_01",
                "author": "PriyaBuilds",
                "text": "The two-hop OAuth diagram finally made MCP auth click for me! Please keep doing architecture deep dives instead of news roundups.",
                "like_count": 61,
                "published_at": "2026-12-26T19:45:00Z",
            },
            {
                "platform": "youtube",
                "content_id": "yt_02",
                "author": "MarcoCode",
                "text": "Part 2 at 06:30 saved us hours of debugging. Would love a breakdown on Instagram Reels retention next.",
                "like_count": 37,
                "published_at": "2026-12-22T14:20:00Z",
            },
            {
                "platform": "instagram",
                "content_id": "ig_01",
                "author": "sara.creates",
                "text": "Saved this immediately! Can you share the exact carousel template you use for architecture breakdowns?",
                "like_count": 42,
                "published_at": "2026-12-25T20:15:00Z",
            },
            {
                "platform": "instagram",
                "content_id": "ig_02",
                "author": "alex_growth",
                "text": "Slide 4 about save-rate vs likes is gold. Do you post carousels on Tuesday or Thursday?",
                "like_count": 29,
                "published_at": "2026-12-21T18:05:00Z",
            },
            {
                "platform": "facebook",
                "content_id": "fb_01",
                "author": "Jordan Miller",
                "text": "Love that this runs locally without sending tokens to a third-party SaaS. Does it support multiple YouTube Brand Accounts?",
                "like_count": 18,
                "published_at": "2026-12-24T17:12:00Z",
            },
            {
                "platform": "facebook",
                "content_id": "fb_02",
                "author": "Elena Torres",
                "text": "I always check 30-second retention first on YouTube and shares-per-reach on IG Reels.",
                "like_count": 14,
                "published_at": "2026-12-19T16:40:00Z",
            },
        ]
        filtered = [c for c in samples if c["platform"] == platform]
        if content_id:
            filtered = [c for c in filtered if c["content_id"] == content_id]
        return filtered[:limit]
