"""Shared date range parsing, analytics math, and connector base utilities."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class ConnectorError(RuntimeError):
    """Raised when an upstream platform API returns an error."""


@dataclass(frozen=True)
class DateRange:
    start_date: date
    end_date: date

    @property
    def days(self) -> int:
        return (self.end_date - self.start_date).days + 1

    @property
    def start_iso(self) -> str:
        return self.start_date.isoformat()

    @property
    def end_iso(self) -> str:
        return self.end_date.isoformat()

    @property
    def since_unix(self) -> int:
        return int(datetime(self.start_date.year, self.start_date.month, self.start_date.day, tzinfo=timezone.utc).timestamp())

    @property
    def until_unix(self) -> int:
        end_dt = datetime(self.end_date.year, self.end_date.month, self.end_date.day, 23, 59, 59, tzinfo=timezone.utc)
        return int(end_dt.timestamp())

    def previous_period(self) -> "DateRange":
        prev_end = self.start_date - timedelta(days=1)
        prev_start = prev_end - timedelta(days=self.days - 1)
        return DateRange(start_date=prev_start, end_date=prev_end)


PRESET_DAYS: Dict[str, int] = {
    "last_7d": 7,
    "last_14d": 14,
    "last_28d": 28,
    "last_30d": 30,
    "last_60d": 60,
    "last_90d": 90,
}


def resolve_date_range(
    date_preset: Optional[str] = "last_28d",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> DateRange:
    """Resolve explicit YYYY-MM-DD bounds or a named preset into a DateRange."""
    today = datetime.now(timezone.utc).date()
    # Most analytics APIs lag by 1 day for finalized numbers
    default_end = today - timedelta(days=1)

    if start_date and end_date:
        s = date.fromisoformat(start_date)
        e = date.fromisoformat(end_date)
        if s > e:
            raise ValueError(f"start_date ({start_date}) must be on or before end_date ({end_date}).")
        return DateRange(start_date=s, end_date=e)

    preset_key = (date_preset or "last_28d").strip().lower()
    if preset_key not in PRESET_DAYS:
        raise ValueError(f"Unsupported date_preset '{date_preset}'. Choose one of: {', '.join(PRESET_DAYS)}")

    days = PRESET_DAYS[preset_key]
    s = default_end - timedelta(days=days - 1)
    return DateRange(start_date=s, end_date=default_end)


def pct_change(current: float, previous: float) -> Optional[float]:
    if previous == 0:
        return None if current == 0 else 100.0
    return round(((current - previous) / abs(previous)) * 100.0, 2)


def safe_rate(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100.0, 2)


def parse_iso8601_duration_seconds(duration: str) -> int:
    """Parse YouTube ISO-8601 duration strings like 'PT12M34S' or 'PT58S'."""
    if not duration or not duration.startswith("PT"):
        return 0
    total = 0
    num = ""
    for ch in duration[2:]:
        if ch.isdigit():
            num += ch
        elif ch == "H" and num:
            total += int(num) * 3600
            num = ""
        elif ch == "M" and num:
            total += int(num) * 60
            num = ""
        elif ch == "S" and num:
            total += int(num)
            num = ""
    return total


def rank_outliers(
    items: List[Dict[str, Any]],
    metric_key: str,
    top_n: int = 5,
) -> Dict[str, Any]:
    """Rank content against the channel median so an agent can spot winners and underperformers."""
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for item in items:
        val = item.get("metrics", {}).get(metric_key)
        if isinstance(val, (int, float)):
            scored.append((float(val), item))

    if not scored:
        return {
            "metric": metric_key,
            "sample_size": 0,
            "median": 0.0,
            "average": 0.0,
            "top_performers": [],
            "bottom_performers": [],
        }

    values = [s[0] for s in scored]
    med = float(statistics.median(values))
    avg = round(sum(values) / len(values), 2)

    scored_sorted = sorted(scored, key=lambda x: x[0], reverse=True)

    def _annotate(entry: Tuple[float, Dict[str, Any]]) -> Dict[str, Any]:
        val, obj = entry
        ratio = round(val / med, 2) if med > 0 else None
        return {
            "content_id": obj.get("content_id"),
            "platform": obj.get("platform"),
            "title": obj.get("title"),
            "content_type": obj.get("content_type"),
            "published_at": obj.get("published_at"),
            "permalink": obj.get("permalink"),
            "metric_value": val,
            "vs_median_multiplier": ratio,
            "metrics": obj.get("metrics", {}),
        }

    top_items = [_annotate(x) for x in scored_sorted[:top_n]]
    bottom_items = [_annotate(x) for x in reversed(scored_sorted[-top_n:])]
    return {
        "metric": metric_key,
        "sample_size": len(scored),
        "median": round(med, 2),
        "average": avg,
        "top_performers": top_items,
        "bottom_performers": bottom_items,
    }


_SENSITIVE_QUERY_KEYS = frozenset({"access_token", "client_secret", "key", "refresh_token", "appsecret_proof"})
_SENSITIVE_TEXT_RE = re.compile(
    r"((?:access_token|client_secret|refresh_token|appsecret_proof|key)=)([^&\s\"'<>]+)",
    re.IGNORECASE,
)


def redact_secrets_in_text(text: str) -> str:
    """Redact sensitive query parameter values (such as access_token or API keys) from strings/errors."""
    if not text:
        return text
    return _SENSITIVE_TEXT_RE.sub(r"\1[REDACTED]", text)


def _strip_sensitive_url_params(value: str) -> str:
    """Remove sensitive query parameters (e.g. Meta's paging.next access_token) from URLs."""
    if "://" not in value or "?" not in value:
        return redact_secrets_in_text(value)
    parts = urlsplit(value)
    filtered = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in _SENSITIVE_QUERY_KEYS]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment))


def sanitize_upstream_payload(data: Any) -> Any:
    """
    Recursively scrub upstream API JSON payloads so raw access tokens (e.g. Meta Graph API
    `paging.previous` / `paging.next` URLs) are never exposed to AI agents or logs.
    """
    if isinstance(data, dict):
        return {k: sanitize_upstream_payload(v) for k, v in data.items()}
    if isinstance(data, list):
        return [sanitize_upstream_payload(v) for v in data]
    if isinstance(data, str):
        if "access_token=" in data or "client_secret=" in data or "refresh_token=" in data or "key=" in data:
            return _strip_sensitive_url_params(data)
        return data
    return data

