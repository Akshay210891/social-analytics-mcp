"""Unified analytics router: resolves vault tokens, auto-refreshes expired Hop-1 tokens, and routes queries."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx

from social_mcp.config import Settings
from social_mcp.connectors.base import ConnectorError, DateRange, rank_outliers, resolve_date_range
from social_mcp.connectors.demo import DemoConnector
from social_mcp.connectors.facebook import FacebookConnector
from social_mcp.connectors.instagram import InstagramConnector
from social_mcp.connectors.youtube import YouTubeConnector
from social_mcp.storage.vault import EncryptedVault, UpstreamAccount
from social_mcp.upstream.google_oauth import refresh_google_token
from social_mcp.upstream.instagram_oauth import refresh_instagram_token
from social_mcp.upstream.meta_oauth import refresh_meta_long_lived_token

SUPPORTED_PLATFORMS = ("youtube", "instagram", "facebook")


class AnalyticsRouter:
    """
    Runtime execution engine (equivalent to Windsor's query router):
    1. Identifies the user's stored upstream account(s) in EncryptedVault.
    2. Silently refreshes expired Google/Meta/Instagram OAuth tokens before calling upstream APIs.
    3. Falls back to realistic demo data when DEMO_MODE=true and no real accounts are linked yet.
    """

    def __init__(
        self,
        settings: Settings,
        vault: EncryptedVault,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.settings = settings
        self.vault = vault
        self.http_client = http_client
        self.youtube = YouTubeConnector(client=http_client, api_key=settings.youtube_api_key)
        self.instagram = InstagramConnector(
            api_version=settings.meta_graph_api_version,
            client=http_client,
        )
        self.facebook = FacebookConnector(
            api_version=settings.meta_graph_api_version,
            client=http_client,
        )
        self.demo = DemoConnector()

    def _normalize_platforms(self, platform: Optional[str]) -> List[str]:
        if not platform or platform.strip().lower() in {"all", "*"}:
            return list(SUPPORTED_PLATFORMS)
        p = platform.strip().lower()
        if p not in SUPPORTED_PLATFORMS:
            raise ValueError(f"Unsupported platform '{platform}'. Use one of: youtube, instagram, facebook, all.")
        return [p]

    async def _ensure_fresh_token(self, account: UpstreamAccount) -> UpstreamAccount:
        # Instagram Direct long-lived tokens must be refreshed *before* expiry (proactively within 7 days)
        if (
            account.platform == "instagram"
            and account.metadata.get("auth_provider") == "instagram_direct"
            and account.expires_at is not None
        ):
            remaining = account.expires_at - int(time.time())
            if 0 < remaining < 7 * 86400:
                refreshed = await refresh_instagram_token(
                    account.access_token,
                    client=self.http_client,
                )
                self.vault.update_upstream_tokens(
                    account.id,
                    access_token=refreshed["access_token"],
                    expires_at=refreshed["expires_at"],
                    refresh_token=refreshed["access_token"],
                )
                updated = self.vault.get_upstream_account(account.id, user_id=account.user_id)
                return updated or account
            return account

        if not account.is_expired:
            return account

        if account.platform == "youtube" and account.refresh_token and self.settings.google_configured:
            refreshed = await refresh_google_token(
                self.settings,
                account.refresh_token,
                client=self.http_client,
            )
            self.vault.update_upstream_tokens(
                account.id,
                access_token=refreshed["access_token"],
                expires_at=refreshed["expires_at"],
                refresh_token=refreshed.get("refresh_token"),
            )
            updated = self.vault.get_upstream_account(account.id, user_id=account.user_id)
            return updated or account

        if account.platform in ("instagram", "facebook") and account.refresh_token and self.settings.meta_configured:
            refreshed = await refresh_meta_long_lived_token(
                self.settings,
                account.refresh_token,
                client=self.http_client,
            )
            self.vault.update_upstream_tokens(
                account.id,
                access_token=refreshed["access_token"],
                expires_at=refreshed["expires_at"],
            )
            updated = self.vault.get_upstream_account(account.id, user_id=account.user_id)
            return updated or account

        return account

    def _resolve_accounts(
        self,
        *,
        user_id: str,
        platform: Optional[str] = None,
        account_id: Optional[str] = None,
    ) -> List[UpstreamAccount]:
        if account_id:
            acc = self.vault.get_upstream_account(account_id, user_id=user_id)
            return [acc] if acc else []
        platforms = self._normalize_platforms(platform)
        accounts: List[UpstreamAccount] = []
        for p in platforms:
            accounts.extend(self.vault.list_upstream_accounts(platform=p, user_id=user_id))
        return accounts

    def list_connected_accounts(
        self,
        *,
        user_id: str,
        platform: Optional[str] = None,
    ) -> Dict[str, Any]:
        real_accounts = self._resolve_accounts(user_id=user_id, platform=platform)
        if real_accounts:
            return {
                "mode": "live",
                "count": len(real_accounts),
                "accounts": [a.public_summary() for a in real_accounts],
            }
        if self.settings.demo_mode:
            platforms = self._normalize_platforms(platform)
            demo_list: List[Dict[str, Any]] = []
            for p in platforms:
                demo_list.extend(self.demo.list_accounts(platform=p))
            return {
                "mode": "demo",
                "note": "No live OAuth accounts connected yet; serving synthetic demo data (SOCIAL_MCP_DEMO_MODE=true). Visit /onboard to connect YouTube/Instagram/Facebook.",
                "count": len(demo_list),
                "accounts": demo_list,
            }
        return {
            "mode": "live",
            "count": 0,
            "accounts": [],
            "note": f"No accounts connected. Open {self.settings.base_url}/onboard to connect YouTube, Instagram, or Facebook.",
        }

    async def get_channel_overview(
        self,
        *,
        user_id: str,
        platform: Optional[str] = "all",
        account_id: Optional[str] = None,
        date_preset: str = "last_28d",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        dr = resolve_date_range(date_preset=date_preset, start_date=start_date, end_date=end_date)
        accounts = self._resolve_accounts(user_id=user_id, platform=platform, account_id=account_id)

        overviews: List[Dict[str, Any]] = []
        if accounts:
            for acc in accounts:
                fresh = await self._ensure_fresh_token(acc)
                if fresh.platform == "youtube":
                    overviews.append(await self.youtube.get_channel_overview(fresh, dr))
                elif fresh.platform == "instagram":
                    overviews.append(await self.instagram.get_channel_overview(fresh, dr))
                elif fresh.platform == "facebook":
                    overviews.append(await self.facebook.get_channel_overview(fresh, dr))
        elif self.settings.demo_mode:
            for p in self._normalize_platforms(platform):
                overviews.append(self.demo.get_channel_overview(p, dr))
        else:
            raise ConnectorError(
                f"No connected accounts found for platform='{platform}'. Connect accounts at {self.settings.base_url}/onboard."
            )

        total_followers = sum(
            o.get("lifetime", {}).get("subscribers", o.get("lifetime", {}).get("followers", 0))
            for o in overviews
        )
        total_reach_or_views = sum(
            o.get("period_metrics", {}).get("views", o.get("period_metrics", {}).get("reach", 0))
            for o in overviews
        )

        return {
            "period": {"start_date": dr.start_iso, "end_date": dr.end_iso, "days": dr.days},
            "cross_platform_summary": {
                "connected_channels": len(overviews),
                "combined_audience_size": total_followers,
                "combined_period_views_or_reach": total_reach_or_views,
            },
            "channels": overviews,
        }

    async def get_content_performance(
        self,
        *,
        user_id: str,
        platform: Optional[str] = "all",
        account_id: Optional[str] = None,
        date_preset: str = "last_28d",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 15,
    ) -> Dict[str, Any]:
        dr = resolve_date_range(date_preset=date_preset, start_date=start_date, end_date=end_date)
        accounts = self._resolve_accounts(user_id=user_id, platform=platform, account_id=account_id)

        items: List[Dict[str, Any]] = []
        if accounts:
            for acc in accounts:
                fresh = await self._ensure_fresh_token(acc)
                if fresh.platform == "youtube":
                    items.extend(await self.youtube.get_content_performance(fresh, dr, limit=limit))
                elif fresh.platform == "instagram":
                    items.extend(await self.instagram.get_content_performance(fresh, dr, limit=limit))
                elif fresh.platform == "facebook":
                    items.extend(await self.facebook.get_content_performance(fresh, dr, limit=limit))
        elif self.settings.demo_mode:
            for p in self._normalize_platforms(platform):
                items.extend(self.demo.get_content_performance(p, dr, limit=limit))
        else:
            raise ConnectorError(f"No connected accounts for platform='{platform}'.")

        return {
            "period": {"start_date": dr.start_iso, "end_date": dr.end_iso, "days": dr.days},
            "count": len(items),
            "items": items,
        }

    async def get_top_and_bottom_performers(
        self,
        *,
        user_id: str,
        platform: Optional[str] = "all",
        account_id: Optional[str] = None,
        metric: str = "engagement_rate_pct",
        date_preset: str = "last_28d",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        top_n: int = 3,
    ) -> Dict[str, Any]:
        perf = await self.get_content_performance(
            user_id=user_id,
            platform=platform,
            account_id=account_id,
            date_preset=date_preset,
            start_date=start_date,
            end_date=end_date,
            limit=30,
        )
        by_platform: Dict[str, List[Dict[str, Any]]] = {}
        for item in perf["items"]:
            by_platform.setdefault(item["platform"], []).append(item)

        rankings = {
            p: rank_outliers(p_items, metric_key=metric, top_n=top_n)
            for p, p_items in by_platform.items()
        }
        return {
            "period": perf["period"],
            "ranked_by_metric": metric,
            "platforms": rankings,
        }

    async def get_audience_insights(
        self,
        *,
        user_id: str,
        platform: Optional[str] = "all",
        account_id: Optional[str] = None,
        date_preset: str = "last_28d",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        dr = resolve_date_range(date_preset=date_preset, start_date=start_date, end_date=end_date)
        accounts = self._resolve_accounts(user_id=user_id, platform=platform, account_id=account_id)

        insights: List[Dict[str, Any]] = []
        if accounts:
            for acc in accounts:
                fresh = await self._ensure_fresh_token(acc)
                if fresh.platform == "youtube":
                    insights.append(await self.youtube.get_audience_insights(fresh, dr))
                elif fresh.platform == "instagram":
                    insights.append(await self.instagram.get_audience_insights(fresh, dr))
                elif fresh.platform == "facebook":
                    insights.append(await self.facebook.get_audience_insights(fresh, dr))
        elif self.settings.demo_mode:
            for p in self._normalize_platforms(platform):
                insights.append(self.demo.get_audience_insights(p, dr))
        else:
            raise ConnectorError(f"No connected accounts for platform='{platform}'.")

        return {"period": {"start_date": dr.start_iso, "end_date": dr.end_iso}, "insights": insights}

    async def get_trends_timeseries(
        self,
        *,
        user_id: str,
        platform: Optional[str] = "all",
        account_id: Optional[str] = None,
        date_preset: str = "last_28d",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        dr = resolve_date_range(date_preset=date_preset, start_date=start_date, end_date=end_date)
        accounts = self._resolve_accounts(user_id=user_id, platform=platform, account_id=account_id)

        trends: List[Dict[str, Any]] = []
        if accounts:
            for acc in accounts:
                fresh = await self._ensure_fresh_token(acc)
                if fresh.platform == "youtube":
                    trends.append(await self.youtube.get_trends_timeseries(fresh, dr))
                elif fresh.platform == "instagram":
                    trends.append(await self.instagram.get_trends_timeseries(fresh, dr))
                elif fresh.platform == "facebook":
                    trends.append(await self.facebook.get_trends_timeseries(fresh, dr))
        elif self.settings.demo_mode:
            for p in self._normalize_platforms(platform):
                trends.append(self.demo.get_trends_timeseries(p, dr))
        else:
            raise ConnectorError(f"No connected accounts for platform='{platform}'.")

        return {"period": {"start_date": dr.start_iso, "end_date": dr.end_iso}, "trends": trends}

    async def get_comments_sample(
        self,
        *,
        user_id: str,
        platform: Optional[str] = "all",
        account_id: Optional[str] = None,
        content_id: Optional[str] = None,
        limit: int = 20,
    ) -> Dict[str, Any]:
        accounts = self._resolve_accounts(user_id=user_id, platform=platform, account_id=account_id)
        comments: List[Dict[str, Any]] = []
        if accounts:
            for acc in accounts:
                fresh = await self._ensure_fresh_token(acc)
                if fresh.platform == "youtube":
                    comments.extend(await self.youtube.get_comments_sample(fresh, content_id=content_id, limit=limit))
                elif fresh.platform == "instagram":
                    comments.extend(await self.instagram.get_comments_sample(fresh, content_id=content_id, limit=limit))
                elif fresh.platform == "facebook":
                    comments.extend(await self.facebook.get_comments_sample(fresh, content_id=content_id, limit=limit))
        elif self.settings.demo_mode:
            for p in self._normalize_platforms(platform):
                comments.extend(self.demo.get_comments_sample(p, content_id=content_id, limit=limit))
        else:
            raise ConnectorError(f"No connected accounts for platform='{platform}'.")

        return {"count": len(comments), "comments": comments[:limit]}

    async def get_data(
        self,
        *,
        user_id: str,
        platform: str,
        metrics: List[str],
        dimensions: Optional[List[str]] = None,
        date_preset: str = "last_28d",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        account_id: Optional[str] = None,
        filters: Optional[str] = None,
        sort: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Windsor.ai-style flexible query interface across YouTube, Instagram, and Facebook."""
        p = platform.strip().lower()
        if p not in SUPPORTED_PLATFORMS:
            raise ValueError(f"get_data requires a single platform: {', '.join(SUPPORTED_PLATFORMS)}")
        dr = resolve_date_range(date_preset=date_preset, start_date=start_date, end_date=end_date)
        accounts = self._resolve_accounts(user_id=user_id, platform=p, account_id=account_id)

        if accounts:
            fresh = await self._ensure_fresh_token(accounts[0])
            if p == "youtube":
                rows = await self.youtube.get_raw_data(
                    fresh, dr, metrics=metrics, dimensions=dimensions, filters=filters, sort=sort, limit=limit
                )
                return {"platform": p, "account_id": fresh.id, "period": {"start_date": dr.start_iso, "end_date": dr.end_iso}, "rows": rows}
            if p == "instagram":
                raw = await self.instagram.get_raw_data(fresh, dr, metrics=metrics)
                return {"platform": p, "account_id": fresh.id, "period": {"start_date": dr.start_iso, "end_date": dr.end_iso}, "data": raw}
            raw = await self.facebook.get_raw_data(fresh, dr, metrics=metrics)
            return {"platform": p, "account_id": fresh.id, "period": {"start_date": dr.start_iso, "end_date": dr.end_iso}, "data": raw}

        if self.settings.demo_mode:
            ts = self.demo.get_trends_timeseries(p, dr)
            requested = set(metrics)
            filtered_rows = []
            for row in ts["series"][:limit]:
                projected = {"date": row["date"]}
                for k, v in row.items():
                    if k != "date" and (not requested or k in requested):
                        projected[k] = v
                # Include all fields if user asked for platform-native metric names not in demo series
                if len(projected) == 1:
                    projected = dict(row)
                filtered_rows.append(projected)
            return {
                "platform": p,
                "demo_mode": True,
                "period": {"start_date": dr.start_iso, "end_date": dr.end_iso},
                "requested_metrics": metrics,
                "requested_dimensions": dimensions or ["day"],
                "rows": filtered_rows,
            }

        raise ConnectorError(f"No connected {p} account found.")
