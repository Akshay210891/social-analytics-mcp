"""Read-only Meta Graph API connector for Facebook Page Insights."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from social_mcp.connectors.base import ConnectorError, DateRange, pct_change, safe_rate
from social_mcp.storage.vault import UpstreamAccount


class FacebookConnector:
    """Fetches read-only Facebook Page overview, post performance, audience demographics, and comments."""

    def __init__(self, api_version: str = "v21.0", client: Optional[httpx.AsyncClient] = None) -> None:
        self.base_url = f"https://graph.facebook.com/{api_version}"
        self._external_client = client

    async def _get(self, path: str, access_token: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        query = dict(params or {})
        query["access_token"] = access_token
        owns = self._external_client is None
        http = self._external_client or httpx.AsyncClient(timeout=25.0)
        try:
            resp = await http.get(f"{self.base_url}/{path.lstrip('/')}", params=query)
            if resp.status_code >= 400:
                raise ConnectorError(f"Facebook Graph API error ({resp.status_code}) on {path}: {resp.text}")
            return resp.json()
        finally:
            if owns:
                await http.aclose()

    @staticmethod
    def _sum_insight_values(resp: Dict[str, Any]) -> Dict[str, float]:
        totals: Dict[str, float] = {}
        for item in resp.get("data", []):
            name = item.get("name")
            if not name:
                continue
            vals = [v.get("value", 0) for v in item.get("values", []) if isinstance(v.get("value"), (int, float))]
            totals[name] = float(sum(vals))
        return totals

    async def get_channel_overview(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        page = await self._get(
            account.external_id,
            account.access_token,
            {"fields": "id,name,username,fan_count,followers_count"},
        )

        metrics = (
            "page_total_media_view_unique,page_media_view,"
            "page_post_engagements,page_views_total,page_video_views,page_daily_follows_unique"
        )
        curr_raw = await self._get(
            f"{account.external_id}/insights",
            account.access_token,
            {
                "metric": metrics,
                "period": "day",
                "since": date_range.since_unix,
                "until": date_range.until_unix,
            },
        )
        prev_range = date_range.previous_period()
        prev_raw = await self._get(
            f"{account.external_id}/insights",
            account.access_token,
            {
                "metric": metrics,
                "period": "day",
                "since": prev_range.since_unix,
                "until": prev_range.until_unix,
            },
        )
        curr = self._sum_insight_values(curr_raw)
        prev = self._sum_insight_values(prev_raw)

        reach = int(curr.get("page_total_media_view_unique", 0))
        media_views = int(curr.get("page_media_view", 0))
        engagements = int(curr.get("page_post_engagements", 0))
        video_views = int(curr.get("page_video_views", 0))

        return {
            "platform": "facebook",
            "account_id": account.id,
            "handle": account.handle,
            "display_name": page.get("name") or account.display_name,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso, "days": date_range.days},
            "lifetime": {
                "followers": int(page.get("followers_count", account.metadata.get("followers_count", 0))),
                "page_likes": int(page.get("fan_count", account.metadata.get("fan_count", 0))),
            },
            "period_metrics": {
                "reach": reach,
                "media_views": media_views,
                "post_engagements": engagements,
                "engagement_rate_pct": safe_rate(engagements, reach or media_views),
                "page_views": int(curr.get("page_views_total", 0)),
                "video_views": video_views,
                "new_follows": int(curr.get("page_daily_follows_unique", 0)),
            },
            "deltas_vs_previous_period_pct": {
                "reach": pct_change(reach, prev.get("page_total_media_view_unique", 0)),
                "media_views": pct_change(media_views, prev.get("page_media_view", 0)),
                "post_engagements": pct_change(engagements, prev.get("page_post_engagements", 0)),
                "video_views": pct_change(video_views, prev.get("page_video_views", 0)),
            },
        }

    async def get_content_performance(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        posts_resp = await self._get(
            f"{account.external_id}/published_posts",
            account.access_token,
            {
                "fields": (
                    "id,message,created_time,permalink_url,"
                    "shares,reactions.summary(total_count).limit(0),"
                    "comments.summary(total_count).limit(0)"
                ),
                "limit": min(limit, 50),
            },
        )
        results: List[Dict[str, Any]] = []
        for p in posts_resp.get("data", []):
            pid = str(p["id"])
            try:
                ins_resp = await self._get(
                    f"{pid}/insights",
                    account.access_token,
                    {"metric": "post_total_media_view_unique,post_media_view,post_clicks,post_reactions_by_type_total"},
                )
                ins = self._sum_insight_values(ins_resp)
            except ConnectorError:
                ins = {}

            reach = int(ins.get("post_total_media_view_unique", 0))
            views = int(ins.get("post_media_view", reach))
            clicks = int(ins.get("post_clicks", 0))
            reactions = int(p.get("reactions", {}).get("summary", {}).get("total_count", 0))
            comments = int(p.get("comments", {}).get("summary", {}).get("total_count", 0))
            shares = int(p.get("shares", {}).get("count", 0))
            engagements = reactions + comments + shares + clicks
            msg = (p.get("message") or "").strip()
            title = msg.splitlines()[0][:90] if msg else f"Facebook Post ({pid})"

            results.append(
                {
                    "platform": "facebook",
                    "account_id": account.id,
                    "content_id": pid,
                    "content_type": "post",
                    "title": title,
                    "published_at": p.get("created_time"),
                    "permalink": p.get("permalink_url"),
                    "metrics": {
                        "reach": reach,
                        "views": views,
                        "reactions": reactions,
                        "comments": comments,
                        "shares": shares,
                        "clicks": clicks,
                        "total_engagements": engagements,
                        "engagement_rate_pct": safe_rate(engagements, reach or views),
                        "share_rate_pct": safe_rate(shares, reach or views),
                    },
                }
            )
        return results

    async def get_audience_insights(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        try:
            resp = await self._get(
                f"{account.external_id}/insights",
                account.access_token,
                {"metric": "page_follows_country,page_follows_city", "period": "lifetime"},
            )
            data = resp.get("data", [])
        except ConnectorError as exc:
            data = [{"note": str(exc)}]
        return {
            "platform": "facebook",
            "account_id": account.id,
            "handle": account.handle,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso},
            "audience_breakdown": data,
        }

    async def get_trends_timeseries(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        resp = await self._get(
            f"{account.external_id}/insights",
            account.access_token,
            {
                "metric": "page_total_media_view_unique,page_media_view,page_post_engagements,page_video_views",
                "period": "day",
                "since": date_range.since_unix,
                "until": date_range.until_unix,
            },
        )
        by_date: Dict[str, Dict[str, Any]] = {}
        for metric_obj in resp.get("data", []):
            m_name = metric_obj.get("name")
            for point in metric_obj.get("values", []):
                day = str(point.get("end_time", ""))[:10]
                if not day:
                    continue
                by_date.setdefault(day, {"date": day})[m_name] = point.get("value", 0)

        return {
            "platform": "facebook",
            "account_id": account.id,
            "handle": account.handle,
            "granularity": "day",
            "series": [by_date[d] for d in sorted(by_date.keys())],
        }

    async def get_comments_sample(
        self,
        account: UpstreamAccount,
        content_id: Optional[str] = None,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        target_ids: List[str] = []
        if content_id:
            target_ids = [content_id]
        else:
            posts = await self._get(
                f"{account.external_id}/published_posts",
                account.access_token,
                {"fields": "id", "limit": 5},
            )
            target_ids = [str(p["id"]) for p in posts.get("data", [])]

        comments: List[Dict[str, Any]] = []
        for pid in target_ids:
            if len(comments) >= limit:
                break
            resp = await self._get(
                f"{pid}/comments",
                account.access_token,
                {"fields": "id,message,from,created_time,like_count", "limit": min(10, limit - len(comments))},
            )
            for c in resp.get("data", []):
                comments.append(
                    {
                        "platform": "facebook",
                        "content_id": pid,
                        "author": (c.get("from") or {}).get("name", "Facebook User"),
                        "text": c.get("message"),
                        "like_count": int(c.get("like_count", 0)),
                        "published_at": c.get("created_time"),
                    }
                )
        return comments

    async def get_raw_data(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
        metrics: List[str],
        period: str = "day",
    ) -> Dict[str, Any]:
        return await self._get(
            f"{account.external_id}/insights",
            account.access_token,
            {
                "metric": ",".join(metrics),
                "period": period,
                "since": date_range.since_unix,
                "until": date_range.until_unix,
            },
        )
