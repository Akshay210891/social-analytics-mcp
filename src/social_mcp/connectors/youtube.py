"""Read-only YouTube Data API v3 & YouTube Analytics API v2 connector."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from social_mcp.connectors.base import (
    ConnectorError,
    DateRange,
    parse_iso8601_duration_seconds,
    pct_change,
    redact_secrets_in_text,
    safe_rate,
    sanitize_upstream_payload,
)
from social_mcp.storage.vault import UpstreamAccount

YT_DATA_BASE = "https://www.googleapis.com/youtube/v3"
YT_ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"


class YouTubeConnector:
    """Fetches read-only YouTube channel stats, video analytics, audience insights, and comments."""

    def __init__(
        self,
        client: Optional[httpx.AsyncClient] = None,
        api_key: Optional[str] = None,
    ) -> None:
        self._external_client = client
        self.api_key = api_key

    async def _get(
        self,
        url: str,
        access_token: Optional[str],
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        owns = self._external_client is None
        http = self._external_client or httpx.AsyncClient(timeout=25.0)
        headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}
        try:
            resp = await http.get(url, params=params, headers=headers)
            if resp.status_code >= 400:
                safe_err = redact_secrets_in_text(resp.text)
                raise ConnectorError(f"YouTube API error ({resp.status_code}) on {url}: {safe_err}")
            return sanitize_upstream_payload(resp.json())
        finally:
            if owns:
                await http.aclose()

    async def _query_analytics(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
        metrics: str,
        dimensions: Optional[str] = None,
        filters: Optional[str] = None,
        sort: Optional[str] = None,
        max_results: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {
            "ids": f"channel=={account.external_id}",
            "startDate": date_range.start_iso,
            "endDate": date_range.end_iso,
            "metrics": metrics,
        }
        if dimensions:
            params["dimensions"] = dimensions
        if filters:
            params["filters"] = filters
        if sort:
            params["sort"] = sort
        if max_results:
            params["maxResults"] = max_results

        data = await self._get(YT_ANALYTICS_URL, account.access_token, params)
        headers = [h["name"] for h in data.get("columnHeaders", [])]
        rows = data.get("rows", []) or []
        return [dict(zip(headers, row)) for row in rows]

    async def get_channel_overview(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        # 1. Lifetime channel snapshot via Data API
        ch_resp = await self._get(
            f"{YT_DATA_BASE}/channels",
            account.access_token,
            {"part": "snippet,statistics", "id": account.external_id},
        )
        ch_items = ch_resp.get("items", [])
        ch_stats = ch_items[0].get("statistics", {}) if ch_items else {}

        # 2. Current & previous period aggregates via Analytics API
        metric_str = (
            "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
            "likes,comments,shares,subscribersGained,subscribersLost"
        )
        curr_rows = await self._query_analytics(account, date_range, metrics=metric_str)
        prev_rows = await self._query_analytics(account, date_range.previous_period(), metrics=metric_str)

        curr = curr_rows[0] if curr_rows else {}
        prev = prev_rows[0] if prev_rows else {}

        views = int(curr.get("views", 0))
        prev_views = int(prev.get("views", 0))
        watch_minutes = float(curr.get("estimatedMinutesWatched", 0))
        prev_watch_minutes = float(prev.get("estimatedMinutesWatched", 0))
        subs_gained = int(curr.get("subscribersGained", 0))
        subs_lost = int(curr.get("subscribersLost", 0))
        net_subs = subs_gained - subs_lost
        prev_net_subs = int(prev.get("subscribersGained", 0)) - int(prev.get("subscribersLost", 0))
        likes = int(curr.get("likes", 0))
        comments = int(curr.get("comments", 0))
        shares = int(curr.get("shares", 0))

        return {
            "platform": "youtube",
            "account_id": account.id,
            "handle": account.handle,
            "display_name": account.display_name,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso, "days": date_range.days},
            "lifetime": {
                "subscribers": int(ch_stats.get("subscriberCount", account.metadata.get("subscriber_count", 0))),
                "total_views": int(ch_stats.get("viewCount", account.metadata.get("view_count", 0))),
                "total_videos": int(ch_stats.get("videoCount", account.metadata.get("video_count", 0))),
            },
            "period_metrics": {
                "views": views,
                "watch_time_hours": round(watch_minutes / 60.0, 2),
                "avg_view_duration_sec": round(float(curr.get("averageViewDuration", 0)), 1),
                "avg_view_percentage": round(float(curr.get("averageViewPercentage", 0)), 2),
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "engagement_rate_pct": safe_rate(likes + comments + shares, views),
                "subscribers_gained": subs_gained,
                "subscribers_lost": subs_lost,
                "net_subscribers": net_subs,
            },
            "deltas_vs_previous_period_pct": {
                "views": pct_change(views, prev_views),
                "watch_time_hours": pct_change(watch_minutes, prev_watch_minutes),
                "net_subscribers": pct_change(net_subs, prev_net_subs),
                "avg_view_percentage": pct_change(
                    float(curr.get("averageViewPercentage", 0)),
                    float(prev.get("averageViewPercentage", 0)),
                ),
            },
        }

    async def get_content_performance(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        # Step 1: Query top videos in the period from YouTube Analytics API
        analytics_rows = await self._query_analytics(
            account,
            date_range,
            metrics=(
                "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                "likes,comments,shares,subscribersGained,subscribersLost"
            ),
            dimensions="video",
            sort="-views",
            max_results=min(limit, 50),
        )
        video_ids = [str(r["video"]) for r in analytics_rows if r.get("video")]
        if not video_ids:
            return []

        # Step 2: Enrich with titles, publish dates, and durations via Data API
        vid_resp = await self._get(
            f"{YT_DATA_BASE}/videos",
            account.access_token,
            {
                "part": "snippet,contentDetails,statistics",
                "id": ",".join(video_ids),
            },
        )
        meta_by_id = {item["id"]: item for item in vid_resp.get("items", [])}

        results: List[Dict[str, Any]] = []
        for row in analytics_rows:
            vid = str(row["video"])
            meta = meta_by_id.get(vid, {})
            snippet = meta.get("snippet", {})
            duration_sec = parse_iso8601_duration_seconds(
                meta.get("contentDetails", {}).get("duration", "")
            )
            content_type = "short" if 0 < duration_sec <= 60 else "video"
            views = int(row.get("views", 0))
            likes = int(row.get("likes", 0))
            comments = int(row.get("comments", 0))
            shares = int(row.get("shares", 0))
            subs_gained = int(row.get("subscribersGained", 0))
            subs_lost = int(row.get("subscribersLost", 0))

            results.append(
                {
                    "platform": "youtube",
                    "account_id": account.id,
                    "content_id": vid,
                    "content_type": content_type,
                    "title": snippet.get("title", vid),
                    "published_at": snippet.get("publishedAt"),
                    "duration_sec": duration_sec,
                    "permalink": f"https://www.youtube.com/watch?v={vid}",
                    "metrics": {
                        "views": views,
                        "watch_time_hours": round(float(row.get("estimatedMinutesWatched", 0)) / 60.0, 2),
                        "avg_view_duration_sec": round(float(row.get("averageViewDuration", 0)), 1),
                        "avg_view_percentage": round(float(row.get("averageViewPercentage", 0)), 2),
                        "likes": likes,
                        "comments": comments,
                        "shares": shares,
                        "engagement_rate_pct": safe_rate(likes + comments + shares, views),
                        "subscribers_gained": subs_gained,
                        "net_subscribers": subs_gained - subs_lost,
                        "subs_per_1k_views": round((subs_gained / views) * 1000.0, 2) if views > 0 else 0.0,
                    },
                }
            )
        return results

    async def get_audience_insights(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        traffic = await self._query_analytics(
            account,
            date_range,
            metrics="views,estimatedMinutesWatched",
            dimensions="insightTrafficSourceType",
            sort="-views",
            max_results=15,
        )
        demographics = await self._query_analytics(
            account,
            date_range,
            metrics="viewerPercentage",
            dimensions="ageGroup,gender",
            sort="-viewerPercentage",
        )
        countries = await self._query_analytics(
            account,
            date_range,
            metrics="views,estimatedMinutesWatched,averageViewPercentage",
            dimensions="country",
            sort="-views",
            max_results=10,
        )
        return {
            "platform": "youtube",
            "account_id": account.id,
            "handle": account.handle,
            "period": {"start_date": date_range.start_iso, "end_date": date_range.end_iso},
            "traffic_sources": traffic,
            "demographics": demographics,
            "top_countries": countries,
        }

    async def get_trends_timeseries(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
    ) -> Dict[str, Any]:
        rows = await self._query_analytics(
            account,
            date_range,
            metrics="views,estimatedMinutesWatched,averageViewPercentage,likes,comments,subscribersGained,subscribersLost",
            dimensions="day",
            sort="day",
        )
        series = [
            {
                "date": r.get("day"),
                "views": int(r.get("views", 0)),
                "watch_time_hours": round(float(r.get("estimatedMinutesWatched", 0)) / 60.0, 2),
                "avg_view_percentage": round(float(r.get("averageViewPercentage", 0)), 2),
                "likes": int(r.get("likes", 0)),
                "comments": int(r.get("comments", 0)),
                "net_subscribers": int(r.get("subscribersGained", 0)) - int(r.get("subscribersLost", 0)),
            }
            for r in rows
        ]
        return {
            "platform": "youtube",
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
        """
        Fetch recent top comments using strictly read-only `youtube.readonly` scope.

        Note: YouTube's `allThreadsRelatedToChannelId` parameter requires `youtube.force-ssl`,
        whereas querying `commentThreads` per `videoId` from the channel's uploads playlist
        works cleanly under `youtube.readonly`.
        """
        target_video_ids: List[str] = []
        if content_id:
            target_video_ids = [content_id]
        else:
            uploads_playlist = account.metadata.get("uploads_playlist_id")
            if not uploads_playlist and account.external_id.startswith("UC"):
                uploads_playlist = "UU" + account.external_id[2:]
            if uploads_playlist:
                pl_data = await self._get(
                    f"{YT_DATA_BASE}/playlistItems",
                    account.access_token,
                    {
                        "part": "contentDetails",
                        "playlistId": uploads_playlist,
                        "maxResults": 10,
                    },
                )
                target_video_ids = [
                    str(it["contentDetails"]["videoId"])
                    for it in pl_data.get("items", [])
                    if it.get("contentDetails", {}).get("videoId")
                ]

        comments: List[Dict[str, Any]] = []
        for vid in target_video_ids:
            if len(comments) >= limit:
                break
            ct_params: Dict[str, Any] = {
                "part": "snippet",
                "videoId": vid,
                "maxResults": min(20, limit - len(comments)),
                "order": "relevance",
                "textFormat": "plainText",
            }
            ct_token: Optional[str] = account.access_token
            if self.api_key:
                ct_params["key"] = self.api_key
                ct_token = None
            try:
                data = await self._get(
                    f"{YT_DATA_BASE}/commentThreads",
                    ct_token,
                    ct_params,
                )
            except ConnectorError as exc:
                msg = str(exc)
                # Skip videos that have comments disabled (403 commentsDisabled)
                if "commentsDisabled" in msg:
                    continue
                if "insufficientPermissions" in msg or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in msg:
                    raise ConnectorError(
                        "YouTube commentThreads.list requires either (a) YOUTUBE_API_KEY set in .env "
                        "(for public comments with read-only OAuth), or (b) reconnecting YouTube once on /onboard "
                        "to grant the youtube.force-ssl scope."
                    ) from exc
                raise

            for item in data.get("items", []):
                top = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
                comments.append(
                    {
                        "platform": "youtube",
                        "content_id": item.get("snippet", {}).get("videoId") or vid,
                        "author": top.get("authorDisplayName"),
                        "text": top.get("textDisplay"),
                        "like_count": int(top.get("likeCount", 0)),
                        "reply_count": int(item.get("snippet", {}).get("totalReplyCount", 0)),
                        "published_at": top.get("publishedAt"),
                    }
                )
        return comments[:limit]

    async def get_raw_data(
        self,
        account: UpstreamAccount,
        date_range: DateRange,
        metrics: List[str],
        dimensions: Optional[List[str]] = None,
        filters: Optional[str] = None,
        sort: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        return await self._query_analytics(
            account,
            date_range,
            metrics=",".join(metrics),
            dimensions=",".join(dimensions) if dimensions else None,
            filters=filters,
            sort=sort,
            max_results=limit,
        )
