"""Mocked upstream HTTP tests for YouTube, Instagram, Facebook connectors and auto token refresh."""

from __future__ import annotations

import time

import httpx
import pytest
import respx

from social_mcp.config import Settings
from social_mcp.connectors.router import AnalyticsRouter
from social_mcp.storage.vault import EncryptedVault
from social_mcp.upstream.meta_oauth import discover_meta_accounts


@pytest.mark.asyncio
async def test_youtube_auto_refresh_and_overview(test_settings: Settings, vault: EncryptedVault) -> None:
    # Store an EXPIRED YouTube access token to prove runtime auto-refresh works before API call
    vault.upsert_upstream_account(
        platform="youtube",
        external_id="UC_LIVE_01",
        handle="@livechannel",
        display_name="Live Tech Channel",
        access_token="expired-token",
        refresh_token="valid-google-refresh-token",
        expires_at=int(time.time()) - 600,
        scopes=["https://www.googleapis.com/auth/youtube.readonly"],
    )

    with respx.mock(assert_all_called=True) as mock:
        mock.post("https://oauth2.googleapis.com/token").mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "fresh-google-access-token", "expires_in": 3600},
            )
        )
        mock.get("https://www.googleapis.com/youtube/v3/channels").mock(
            return_value=httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "UC_LIVE_01",
                            "statistics": {
                                "subscriberCount": "12500",
                                "viewCount": "850000",
                                "videoCount": "64",
                            },
                        }
                    ]
                },
            )
        )
        analytics_route = mock.get("https://youtubeanalytics.googleapis.com/v2/reports")
        analytics_route.side_effect = [
            httpx.Response(
                200,
                json={
                    "columnHeaders": [
                        {"name": "views"},
                        {"name": "estimatedMinutesWatched"},
                        {"name": "averageViewDuration"},
                        {"name": "averageViewPercentage"},
                        {"name": "likes"},
                        {"name": "comments"},
                        {"name": "shares"},
                        {"name": "subscribersGained"},
                        {"name": "subscribersLost"},
                    ],
                    "rows": [[50000, 180000, 240, 56.5, 2500, 300, 450, 620, 40]],
                },
            ),
            httpx.Response(
                200,
                json={
                    "columnHeaders": [
                        {"name": "views"},
                        {"name": "estimatedMinutesWatched"},
                        {"name": "averageViewDuration"},
                        {"name": "averageViewPercentage"},
                        {"name": "likes"},
                        {"name": "comments"},
                        {"name": "shares"},
                        {"name": "subscribersGained"},
                        {"name": "subscribersLost"},
                    ],
                    "rows": [[40000, 150000, 210, 50.0, 2000, 220, 300, 450, 50]],
                },
            ),
        ]

        async with httpx.AsyncClient() as http:
            router = AnalyticsRouter(settings=test_settings, vault=vault, http_client=http)
            overview = await router.get_channel_overview(
                user_id=EncryptedVault.DEFAULT_USER_ID,
                platform="youtube",
                date_preset="last_28d",
            )

    # Vault must have persisted the refreshed access token
    refreshed_acc = vault.get_upstream_account("youtube:UC_LIVE_01")
    assert refreshed_acc is not None
    assert refreshed_acc.access_token == "fresh-google-access-token"
    assert not refreshed_acc.is_expired

    ch = overview["channels"][0]
    assert ch["platform"] == "youtube"
    assert ch["lifetime"]["subscribers"] == 12500
    assert ch["period_metrics"]["views"] == 50000
    assert ch["period_metrics"]["watch_time_hours"] == 3000.0
    assert ch["period_metrics"]["net_subscribers"] == 580
    assert ch["deltas_vs_previous_period_pct"]["views"] == 25.0


@pytest.mark.asyncio
async def test_meta_discovery_and_instagram_facebook_overview(test_settings: Settings, vault: EncryptedVault) -> None:
    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://graph.facebook.com/v21.0/me/accounts").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "FB_PAGE_01",
                            "name": "Creator Hub Page",
                            "username": "creatorhub",
                            "fan_count": 9000,
                            "followers_count": 9500,
                            "access_token": "page-long-lived-token",
                            "instagram_business_account": {
                                "id": "IG_BIZ_01",
                                "username": "creatorhub_ig",
                                "name": "Creator Hub IG",
                                "followers_count": 21000,
                                "media_count": 115,
                            },
                        }
                    ]
                },
            )
        )
        # Instagram overview calls
        mock.get("https://graph.facebook.com/v21.0/IG_BIZ_01").mock(
            return_value=httpx.Response(
                200,
                json={"id": "IG_BIZ_01", "username": "creatorhub_ig", "name": "Creator Hub IG", "followers_count": 21000, "follows_count": 200, "media_count": 115},
            )
        )
        ig_ins = mock.get("https://graph.facebook.com/v21.0/IG_BIZ_01/insights")
        ig_ins.side_effect = [
            httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "reach", "total_value": {"value": 80000}},
                        {"name": "accounts_engaged", "total_value": {"value": 6400}},
                        {"name": "total_interactions", "total_value": {"value": 9200}},
                        {"name": "profile_views", "total_value": {"value": 5100}},
                    ]
                },
            ),
            httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "reach", "total_value": {"value": 64000}},
                        {"name": "accounts_engaged", "total_value": {"value": 5000}},
                        {"name": "total_interactions", "total_value": {"value": 7000}},
                        {"name": "profile_views", "total_value": {"value": 4500}},
                    ]
                },
            ),
        ]

        # Facebook overview calls
        mock.get("https://graph.facebook.com/v21.0/FB_PAGE_01").mock(
            return_value=httpx.Response(
                200,
                json={"id": "FB_PAGE_01", "name": "Creator Hub Page", "fan_count": 9000, "followers_count": 9500},
            )
        )
        fb_ins = mock.get("https://graph.facebook.com/v21.0/FB_PAGE_01/insights")
        fb_ins.side_effect = [
            httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "page_total_media_view_unique", "values": [{"value": 15000}, {"value": 15000}]},
                        {"name": "page_media_view", "values": [{"value": 20000}, {"value": 22000}]},
                        {"name": "page_post_engagements", "values": [{"value": 1200}, {"value": 900}]},
                        {"name": "page_video_views", "values": [{"value": 8000}]},
                    ]
                },
            ),
            httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "page_total_media_view_unique", "values": [{"value": 25000}]},
                        {"name": "page_media_view", "values": [{"value": 35000}]},
                        {"name": "page_post_engagements", "values": [{"value": 1750}]},
                        {"name": "page_video_views", "values": [{"value": 7000}]},
                    ]
                },
            ),
        ]

        async with httpx.AsyncClient() as http:
            discovered = await discover_meta_accounts(
                test_settings,
                user_access_token="meta-user-token",
                user_expires_at=int(time.time()) + 86400 * 60,
                client=http,
            )
            assert len(discovered) == 2
            for acc in discovered:
                vault.upsert_upstream_account(**acc)

            router = AnalyticsRouter(settings=test_settings, vault=vault, http_client=http)
            ig_ov = await router.get_channel_overview(user_id=EncryptedVault.DEFAULT_USER_ID, platform="instagram")
            fb_ov = await router.get_channel_overview(user_id=EncryptedVault.DEFAULT_USER_ID, platform="facebook")

    assert ig_ov["channels"][0]["period_metrics"]["reach"] == 80000
    assert ig_ov["channels"][0]["deltas_vs_previous_period_pct"]["reach"] == 25.0
    assert fb_ov["channels"][0]["period_metrics"]["reach"] == 30000
    assert fb_ov["channels"][0]["deltas_vs_previous_period_pct"]["reach"] == 20.0


@pytest.mark.asyncio
async def test_instagram_direct_login_no_facebook_page(test_settings: Settings, vault: EncryptedVault) -> None:
    from social_mcp.upstream.instagram_oauth import discover_instagram_profile, exchange_instagram_code

    ig_settings = Settings(
        **{
            **test_settings.__dict__,
            "instagram_app_id": "test-ig-app-id",
            "instagram_app_secret": "test-ig-app-secret",
        }
    )

    with respx.mock(assert_all_called=True) as mock:
        mock.post("https://api.instagram.com/oauth/access_token").mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "short-ig-token", "user_id": 17841499999},
            )
        )
        mock.get("https://graph.instagram.com/access_token").mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "long-ig-token", "expires_in": 3 * 86400},
            )
        )
        mock.get("https://graph.instagram.com/v21.0/me").mock(
            return_value=httpx.Response(
                200,
                json={
                    "user_id": "17841499999",
                    "username": "standalone_creator",
                    "name": "Standalone Creator",
                    "account_type": "MEDIA_CREATOR",
                    "followers_count": 14500,
                    "follows_count": 180,
                    "media_count": 72,
                },
            )
        )
        # Because expires_in is 3 days (< 7 days), router proactively refreshes via ig_refresh_token
        mock.get("https://graph.instagram.com/refresh_access_token").mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "refreshed-long-ig-token", "expires_in": 60 * 86400},
            )
        )
        ig_direct_ins = mock.get("https://graph.instagram.com/v21.0/17841499999/insights")
        ig_direct_ins.side_effect = [
            httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "reach", "total_value": {"value": 42000}},
                        {"name": "accounts_engaged", "total_value": {"value": 3100}},
                        {"name": "total_interactions", "total_value": {"value": 4600}},
                    ]
                },
            ),
            httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "reach", "total_value": {"value": 35000}},
                        {"name": "accounts_engaged", "total_value": {"value": 2500}},
                        {"name": "total_interactions", "total_value": {"value": 3600}},
                    ]
                },
            ),
        ]

        async with httpx.AsyncClient() as http:
            tokens = await exchange_instagram_code(ig_settings, code="raw-code#_", client=http)
            profile = await discover_instagram_profile(
                ig_settings,
                access_token=tokens["access_token"],
                expires_at=tokens["expires_at"],
                fallback_user_id=tokens["user_id"],
                client=http,
            )
            vault.upsert_upstream_account(**profile)

            router = AnalyticsRouter(settings=ig_settings, vault=vault, http_client=http)
            ov = await router.get_channel_overview(user_id=EncryptedVault.DEFAULT_USER_ID, platform="instagram")

    stored = vault.get_upstream_account("instagram:17841499999")
    assert stored is not None
    assert stored.access_token == "refreshed-long-ig-token"
    assert stored.metadata["auth_provider"] == "instagram_direct"
    assert ov["channels"][0]["handle"] == "@standalone_creator"
    assert ov["channels"][0]["period_metrics"]["reach"] == 42000
    assert ov["channels"][0]["deltas_vs_previous_period_pct"]["reach"] == 20.0


@pytest.mark.asyncio
async def test_youtube_comments_uses_uploads_playlist_video_ids(test_settings: Settings, vault: EncryptedVault) -> None:
    vault.upsert_upstream_account(
        platform="youtube",
        external_id="UC_COMMENTS_01",
        handle="@commenttest",
        display_name="Comment Test",
        access_token="valid-readonly-token",
        expires_at=int(time.time()) + 3600,
        scopes=["https://www.googleapis.com/auth/youtube.readonly"],
        metadata={"uploads_playlist_id": "UU_COMMENTS_01"},
    )

    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://www.googleapis.com/youtube/v3/playlistItems").mock(
            return_value=httpx.Response(
                200,
                json={
                    "items": [
                        {"contentDetails": {"videoId": "vid_disabled"}},
                        {"contentDetails": {"videoId": "vid_ok"}},
                    ]
                },
            )
        )
        ct_route = mock.get("https://www.googleapis.com/youtube/v3/commentThreads")
        ct_route.side_effect = [
            httpx.Response(403, json={"error": {"errors": [{"reason": "commentsDisabled"}]}}),
            httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {
                                "videoId": "vid_ok",
                                "totalReplyCount": 2,
                                "topLevelComment": {
                                    "snippet": {
                                        "authorDisplayName": "ViewerOne",
                                        "textDisplay": "Great breakdown!",
                                        "likeCount": 12,
                                        "publishedAt": "2026-12-27T12:00:00Z",
                                    }
                                },
                            }
                        }
                    ]
                },
            ),
        ]

        async with httpx.AsyncClient() as http:
            router = AnalyticsRouter(settings=test_settings, vault=vault, http_client=http)
            res = await router.get_comments_sample(
                user_id=EncryptedVault.DEFAULT_USER_ID,
                platform="youtube",
                limit=10,
            )

    assert res["count"] == 1
    assert res["comments"][0]["content_id"] == "vid_ok"
    assert res["comments"][0]["text"] == "Great breakdown!"


def test_meta_oauth_scope_modes(test_settings: Settings) -> None:
    from social_mcp.upstream.meta_oauth import build_meta_authorize_url

    fb_only = build_meta_authorize_url(test_settings, state="s1", include_linked_instagram=False)
    fb_plus_ig = build_meta_authorize_url(test_settings, state="s2", include_linked_instagram=True)

    assert "pages_show_list" in fb_only
    assert "instagram_basic" not in fb_only
    assert "instagram_basic" in fb_plus_ig
    assert "instagram_manage_insights" in fb_plus_ig


@pytest.mark.asyncio
async def test_meta_unified_instagram_login(test_settings: Settings, vault: EncryptedVault) -> None:
    from social_mcp.upstream.meta_oauth import (
        build_meta_unified_instagram_url,
        discover_unified_instagram_accounts,
        exchange_meta_unified_instagram_code,
    )

    unified_settings = Settings(
        **{
            **test_settings.__dict__,
            "base_url": "https://localtest.me:8765",
            "meta_ig_config_id": "123456789012345",
        }
    )

    auth_url = build_meta_unified_instagram_url(unified_settings, state="st-unified")
    assert "config_id=123456789012345" in auth_url
    assert "prompt=login" in auth_url
    assert "localtest.me%3A8765%2Fonboard%2Fcallback%2Finstagram" in auth_url

    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://graph.facebook.com/v21.0/oauth/access_token").mock(
            return_value=httpx.Response(200, json={"access_token": "suat-unified-token"})
        )
        mock.get("https://graph.facebook.com/v21.0/me/assigned_instagram_accounts").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "17841488888",
                            "username": "yugdrop_ig",
                            "name": "YugDrop",
                            "followers_count": 4200,
                            "media_count": 35,
                        }
                    ]
                },
            )
        )
        mock.get("https://graph.facebook.com/v21.0/17841488888").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": "17841488888",
                    "username": "yugdrop_ig",
                    "name": "YugDrop",
                    "followers_count": 4200,
                    "follows_count": 100,
                    "media_count": 35,
                },
            )
        )
        ig_ins = mock.get("https://graph.facebook.com/v21.0/17841488888/insights")
        ig_ins.side_effect = [
            httpx.Response(200, json={"data": [{"name": "reach", "total_value": {"value": 12000}}]}),
            httpx.Response(200, json={"data": [{"name": "reach", "total_value": {"value": 10000}}]}),
        ]

        async with httpx.AsyncClient() as http:
            tokens = await exchange_meta_unified_instagram_code(
                unified_settings,
                code="unified-code-123#_",
                client=http,
            )
            assert tokens["expires_at"] is None
            accounts = await discover_unified_instagram_accounts(
                unified_settings,
                access_token=tokens["access_token"],
                expires_at=tokens["expires_at"],
                client=http,
            )
            assert len(accounts) == 1
            assert accounts[0]["handle"] == "@yugdrop_ig"
            assert accounts[0]["metadata"]["auth_provider"] == "meta_unified_login"
            vault.upsert_upstream_account(**accounts[0])

            router = AnalyticsRouter(settings=unified_settings, vault=vault, http_client=http)
            ov = await router.get_channel_overview(user_id=EncryptedVault.DEFAULT_USER_ID, platform="instagram")

    assert ov["channels"][0]["period_metrics"]["reach"] == 12000
    assert ov["channels"][0]["deltas_vs_previous_period_pct"]["reach"] == 20.0


@pytest.mark.asyncio
async def test_facebook_token_redaction_and_metric_fallback(test_settings: Settings, vault: EncryptedVault) -> None:
    import json

    secret_token = "EAASuperSecretPageToken123456"
    vault.upsert_upstream_account(
        platform="facebook",
        external_id="FB_PAGE_SEC",
        handle="@secpage",
        display_name="Sec Page",
        access_token=secret_token,
        refresh_token=None,
        expires_at=int(time.time()) + 86400 * 60,
        scopes=["pages_show_list", "pages_read_engagement", "read_insights"],
        metadata={"fan_count": 100, "followers_count": 110},
    )

    with respx.mock(assert_all_called=True) as mock:
        # 1. Raw get_data response containing Meta paging URLs with embedded access_token
        raw_route = mock.get("https://graph.facebook.com/v21.0/FB_PAGE_SEC/insights").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [{"name": "page_media_view", "values": [{"value": 500}]}],
                    "paging": {
                        "previous": f"https://graph.facebook.com/v21.0/FB_PAGE_SEC/insights?access_token={secret_token}&metric=page_media_view",
                        "next": f"https://graph.facebook.com/v21.0/FB_PAGE_SEC/insights?access_token={secret_token}&metric=page_media_view",
                    },
                },
            )
        )

        async with httpx.AsyncClient() as http:
            router = AnalyticsRouter(settings=test_settings, vault=vault, http_client=http)
            raw = await router.get_data(
                user_id=EncryptedVault.DEFAULT_USER_ID,
                platform="facebook",
                metrics=["page_media_view"],
                date_preset="last_7d",
            )

        # Verify Authorization Bearer header was used (not URL access_token query param)
        sent_req = raw_route.calls.last.request
        assert sent_req.headers.get("Authorization") == f"Bearer {secret_token}"
        assert "access_token" not in str(sent_req.url)

        # Verify paging URLs were scrubbed so the live token never leaks to the AI agent
        serialized = json.dumps(raw)
        assert secret_token not in serialized
        assert "access_token=" not in serialized
        assert "metric=page_media_view" in raw["data"]["paging"]["next"]

    # 2. Resilient fallback when Meta rejects one deprecated metric in a batch with (#100)
    with respx.mock() as mock:
        mock.get("https://graph.facebook.com/v21.0/FB_PAGE_SEC").mock(
            return_value=httpx.Response(
                200,
                json={"id": "FB_PAGE_SEC", "name": "Sec Page", "fan_count": 100, "followers_count": 110},
            )
        )

        def _insights_handler(request: httpx.Request) -> httpx.Response:
            metric = request.url.params.get("metric", "")
            if "," in metric:
                return httpx.Response(
                    400,
                    json={"error": {"message": "(#100) The value must be a valid insights metric", "code": 100}},
                )
            if metric == "page_video_views":
                return httpx.Response(
                    400,
                    json={"error": {"message": "(#100) The value must be a valid insights metric", "code": 100}},
                )
            return httpx.Response(200, json={"data": [{"name": metric, "values": [{"value": 250}]}]})

        mock.get("https://graph.facebook.com/v21.0/FB_PAGE_SEC/insights").mock(side_effect=_insights_handler)

        async with httpx.AsyncClient() as http:
            router = AnalyticsRouter(settings=test_settings, vault=vault, http_client=http)
            ov = await router.get_channel_overview(user_id=EncryptedVault.DEFAULT_USER_ID, platform="facebook")

    assert ov["channels"][0]["period_metrics"]["reach"] == 250
    assert ov["channels"][0]["period_metrics"]["media_views"] == 250
    assert ov["channels"][0]["period_metrics"]["video_views"] == 0


@pytest.mark.asyncio
async def test_meta_discovery_granular_scopes_fallback(test_settings: Settings) -> None:
    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://graph.facebook.com/v21.0/me/accounts").mock(
            return_value=httpx.Response(
                200,
                json={"data": [{"id": "FB_PAGE_A", "name": "Brand A", "access_token": "tok-a"}]},
            )
        )
        mock.get("https://graph.facebook.com/v21.0/debug_token").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": {
                        "granular_scopes": [
                            {"scope": "pages_show_list", "target_ids": ["FB_PAGE_A", "FB_PAGE_B"]}
                        ]
                    }
                },
            )
        )
        mock.get("https://graph.facebook.com/v21.0/FB_PAGE_B").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": "FB_PAGE_B",
                    "name": "Brand B",
                    "username": "brandb",
                    "fan_count": 42,
                    "followers_count": 45,
                    "access_token": "tok-b",
                },
            )
        )
        async with httpx.AsyncClient() as http:
            accounts = await discover_meta_accounts(test_settings, "user-tok", None, client=http)

    by_id = {a["external_id"]: a for a in accounts if a["platform"] == "facebook"}
    assert set(by_id.keys()) == {"FB_PAGE_A", "FB_PAGE_B"}
    assert by_id["FB_PAGE_B"]["handle"] == "@brandb"
    assert by_id["FB_PAGE_B"]["access_token"] == "tok-b"





