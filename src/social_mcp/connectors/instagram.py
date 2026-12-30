"""Read-only Meta Graph API connector for Instagram Business/Creator Insights."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from social_mcp.connectors.base import (
    ConnectorError,
    DateRange,
    pct_change,
    redact_secrets_in_text,
    safe_rate,
    sanitize_upstream_payload,
)
from social_mcp.storage.vault import UpstreamAccount


class InstagramConnector:
    """Fetches read-only Instagram account overview, Reels/Post metrics, audience insights, and comments."""

    def __init__(self, api_version: str = "v21.0", client: Optional[httpx.AsyncClient] = None) -> None:
        self.api_version = api_version
        self.base_url = f"https://graph.facebook.com/{api_version}"
        self.instagram_direct_base_url = f"https://graph.instagram.com/{api_version}"
        self._external_client = client

    def _base_for(self, account: Optional[UpstreamAccount]) -> str:
        if account and account.metadata.get("auth_provider") == "instagram_direct":
            return self.instagram_direct_base_url
        return self.base_url

    async def _get(
        self,
        path: str,
        access_token: str,
        params: Optional[Dict[str, Any]] = None,
        account: Optional[UpstreamAccount] = None,
    ) -> Dict[str, Any]:
        query = dict(params or {})
        base = self._base_for(account)
        headers: Dict[str, str] = {}
        if base == self.instagram_direct_base_url:
            query["access_token"] = access_token
        else:
            headers["Authorization"] = f"Bearer {access_token}"
        owns = self._external_client is None
        http = self._external_client or httpx.AsyncClient(timeout=25.0)
        try:
            resp = await http.get(f"{base}/{path.lstrip('/')}", params=query, headers=headers)
            if resp.status_code >= 400:
                safe_err = redact_secrets_in_text(resp.text)
                raise ConnectorError(f"Instagram Graph API error ({resp.status_code}) on {path}: {safe_err}")
            return sanitize_upstream_payload(resp.json())
        finally:
            if owns:
                await http.aclose()

    @staticmethod
    def _extract_total_value(insights_resp: Dict[str, Any]) -> Dict[str, float]:
        out: Dict[str, float] = {}
        for item in insights_resp.get("data", []):
            name = item.get("name")
            if not name:
                continue
            if "total_value" in item and isinstance(item["total_value"], dict):
                out[name] = float(item["total_value"].get("value", 0))
            elif item.get("values"):
                out[name] = float(sum(float(v.get("value", 0)) for v in item["values"] if isinstance(v.get("value"), (int, float))))
        return out

    async def get_channel_overview(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        profile_path = "me" if account.metadata.get("auth_provider") == "instagram_direct" else account.external_id
        profile = await self._get(
            profile_path,
            account.access_token,
            {"fields": "id,username,name,followers_count,follows_count,media_count"},
            account=account,
        )

        metrics = "reach,accounts_engaged,total_interactions,profile_views,website_clicks,follows_and_unfollows"
        curr_raw = await self._get(
            f"{account.external_id}/insights",
            account.access_token,
            {
                "metric": metrics,
                "period": "day",
                "metric_type": "total_value",
                "since": date_range.since_unix,
                "until": date_range.until_unix,
            },
            account=account,
        )
        prev_range = date_range.previous_period()
        prev_raw = await self._get(
            f"{account.external_id}/insights",
            account.access_token,
            {
                "metric": metrics,
                "period": "day",
                "metric_type": "total_value",
                "since": prev_range.since_unix,
                "until": prev_range.until_unix,
            },
            account=account,
        )
        curr = self._extract_total_value(curr_raw)
        prev = self._extract_total_value(prev_raw)

        reach = int(curr.get("reach", 0))
        interactions = int(curr.get("total_interactions", 0))
        engaged = int(curr.get("accounts_engaged", 0))

        return {
            "platform": "instagram",
            "account_id": account.id,
            "handle": account.handle,
            "display_name": profile.get("name") or account.display_name,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso, "days": date_range.days},
            "lifetime": {
                "followers": int(profile.get("followers_count", account.metadata.get("followers_count", 0))),
                "following": int(profile.get("follows_count", 0)),
                "total_posts": int(profile.get("media_count", account.metadata.get("media_count", 0))),
            },
            "period_metrics": {
                "reach": reach,
                "accounts_engaged": engaged,
                "total_interactions": interactions,
                "engagement_rate_by_reach_pct": safe_rate(interactions, reach),
                "profile_views": int(curr.get("profile_views", 0)),
                "website_clicks": int(curr.get("website_clicks", 0)),
                "net_follows": int(curr.get("follows_and_unfollows", 0)),
            },
            "deltas_vs_previous_period_pct": {
                "reach": pct_change(reach, prev.get("reach", 0)),
                "total_interactions": pct_change(interactions, prev.get("total_interactions", 0)),
                "accounts_engaged": pct_change(engaged, prev.get("accounts_engaged", 0)),
                "profile_views": pct_change(curr.get("profile_views", 0), prev.get("profile_views", 0)),
            },
        }

    async def get_content_performance(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        media_resp = await self._get(
            f"{account.external_id}/media",
            account.access_token,
            {
                "fields": "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count",
                "limit": min(limit, 50),
            },
            account=account,
        )
        items = media_resp.get("data", [])
        results: List[Dict[str, Any]] = []

        for m in items:
            media_id = str(m["id"])
            product = (m.get("media_product_type") or m.get("media_type") or "POST").lower()
            metric_list = "reach,saved,shares,total_interactions,views"
            try:
                ins_resp = await self._get(
                    f"{media_id}/insights",
                    account.access_token,
                    {"metric": metric_list},
                    account=account,
                )
                ins = self._extract_total_value(ins_resp)
            except ConnectorError:
                # Some legacy media items may not support every v21 insight metric
                ins = {}

            reach = int(ins.get("reach", 0))
            views = int(ins.get("views", reach))
            likes = int(m.get("like_count", 0))
            comments = int(m.get("comments_count", 0))
            saves = int(ins.get("saved", 0))
            shares = int(ins.get("shares", 0))
            interactions = int(ins.get("total_interactions", likes + comments + saves + shares))
            caption = (m.get("caption") or "").strip()
            title = caption.splitlines()[0][:90] if caption else f"Instagram {product} ({media_id})"

            results.append(
                {
                    "platform": "instagram",
                    "account_id": account.id,
                    "content_id": media_id,
                    "content_type": product,
                    "title": title,
                    "published_at": m.get("timestamp"),
                    "permalink": m.get("permalink"),
                    "metrics": {
                        "views": views,
                        "reach": reach,
                        "likes": likes,
                        "comments": comments,
                        "saves": saves,
                        "shares": shares,
                        "total_interactions": interactions,
                        "engagement_rate_pct": safe_rate(interactions, reach or views),
                        "save_rate_pct": safe_rate(saves, reach or views),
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
        async def _demo(breakdown: str) -> Any:
            try:
                resp = await self._get(
                    f"{account.external_id}/insights",
                    account.access_token,
                    {
                        "metric": "follower_demographics",
                        "period": "lifetime",
                        "metric_type": "total_value",
                        "breakdown": breakdown,
                    },
                    account=account,
                )
                return resp.get("data", [])
            except ConnectorError as exc:
                return {"note": str(exc)}

        return {
            "platform": "instagram",
            "account_id": account.id,
            "handle": account.handle,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso},
            "demographics_age_gender": await _demo("age,gender"),
            "top_countries": await _demo("country"),
            "top_cities": await _demo("city"),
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
                "metric": "reach,follower_count",
                "period": "day",
                "since": date_range.since_unix,
                "until": date_range.until_unix,
            },
            account=account,
        )
        by_date: Dict[str, Dict[str, Any]] = {}
        for metric_obj in resp.get("data", []):
            m_name = metric_obj.get("name")
            for point in metric_obj.get("values", []):
                day = str(point.get("end_time", ""))[:10]
                if not day:
                    continue
                by_date.setdefault(day, {"date": day})[m_name] = point.get("value", 0)

        series = [by_date[d] for d in sorted(by_date.keys())]
        return {
            "platform": "instagram",
            "account_id": account.id,
            "handle": account.handle,
            "granularity": "day",
            "series": series,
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
            media = await self._get(
                f"{account.external_id}/media",
                account.access_token,
                {"fields": "id", "limit": 5},
                account=account,
            )
            target_ids = [str(m["id"]) for m in media.get("data", [])]

        comments: List[Dict[str, Any]] = []
        for mid in target_ids:
            if len(comments) >= limit:
                break
            resp = await self._get(
                f"{mid}/comments",
                account.access_token,
                {"fields": "id,text,username,timestamp,like_count", "limit": min(10, limit - len(comments))},
                account=account,
            )
            for c in resp.get("data", []):
                comments.append(
                    {
                        "platform": "instagram",
                        "content_id": mid,
                        "author": c.get("username"),
                        "text": c.get("text"),
                        "like_count": int(c.get("like_count", 0)),
                        "published_at": c.get("timestamp"),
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
            account=account,
        )
