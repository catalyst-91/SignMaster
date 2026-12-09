"""Dynamic data sources for widgets (server-side fetched and cached).

All external providers are optional. Data is cached in the database so players
receive the last good value when a provider is unreachable.
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import feedparser
import httpx
from sqlalchemy.orm import Session

from . import integrations, pos
from .models import DataSource

log = logging.getLogger("signmaster.datasources")

USER_AGENT = "SIGNMASTER/0.1 (+self-hosted digital signage)"
KINDS = ("rss", "weather", "json_url", "google_sheet", "push", "powerbi", "quotes",
         "ical", "ms_graph", "salesforce", "instagram", "instagram_business", "linkedin", "x", "youtube",
         "square", "shopify", "lightspeed")

WMO_CODES = {
    0: "Clear", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Showers", 81: "Heavy showers", 82: "Violent showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Severe thunderstorm",
}


def _validate_url(url: str) -> str:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError("URL must be http(s)")
    return url


def _client() -> httpx.Client:
    return httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def parse_rss(content: bytes | str, max_items: int = 20) -> dict[str, Any]:
    feed = feedparser.parse(content)
    items = []
    for e in feed.entries[:max_items]:
        image = None
        for key in ("media_content", "media_thumbnail"):
            if e.get(key):
                image = e[key][0].get("url")
                break
        items.append({"title": e.get("title", ""), "summary": (e.get("summary") or "")[:500],
                      "link": e.get("link"), "published": e.get("published"), "image": image})
    return {"title": feed.feed.get("title", ""), "items": items}


def parse_csv(text: str, max_rows: int = 500) -> dict[str, Any]:
    reader = csv.reader(io.StringIO(text))
    rows = [r for _, r in zip(range(max_rows + 1), reader)]
    if not rows:
        return {"columns": [], "rows": []}
    header, body = rows[0], rows[1:]
    return {"columns": header, "rows": [dict(zip(header, r)) for r in body]}


def google_sheet_csv_url(url: str) -> str:
    """Accept a published-to-web CSV URL or a normal sheet URL and return a CSV export URL.

    Only sheets that are *published to the web* or link-shared are readable without credentials."""
    if "output=csv" in url or "format=csv" in url:
        return url
    if "/spreadsheets/d/" in url:
        sheet_id = url.split("/spreadsheets/d/")[1].split("/")[0]
        gid = "0"
        if "gid=" in url:
            gid = url.split("gid=")[1].split("&")[0].split("#")[0]
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    return url


def fetch_weather(cfg: dict[str, Any]) -> dict[str, Any]:
    """Open-Meteo forecast (no API key). NOTE: Open-Meteo's free public API is licensed for
    non-commercial use; commercial deployments need an Open-Meteo plan or a self-hosted
    Open-Meteo instance (set ``base_url``)."""
    lat, lon = float(cfg["latitude"]), float(cfg["longitude"])
    base = cfg.get("base_url") or "https://api.open-meteo.com"
    units = cfg.get("units", "metric")
    params = {
        "latitude": lat, "longitude": lon, "timezone": cfg.get("timezone", "auto"),
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 7,
    }
    if units == "imperial":
        params.update({"temperature_unit": "fahrenheit", "wind_speed_unit": "mph"})
    with _client() as c:
        r = c.get(_validate_url(base.rstrip("/") + "/v1/forecast"), params=params)
        r.raise_for_status()
        j = r.json()
    cur = j.get("current", {})
    daily = j.get("daily", {})
    days = []
    for i, d in enumerate(daily.get("time", [])):
        code = daily["weather_code"][i]
        days.append({"date": d, "code": code, "summary": WMO_CODES.get(code, ""),
                     "max": daily["temperature_2m_max"][i], "min": daily["temperature_2m_min"][i],
                     "precip_prob": (daily.get("precipitation_probability_max") or [None] * 7)[i]})
    return {"location": cfg.get("location_name", ""), "units": units,
            "current": {"temp": cur.get("temperature_2m"), "feels_like": cur.get("apparent_temperature"),
                        "humidity": cur.get("relative_humidity_2m"), "wind": cur.get("wind_speed_10m"),
                        "code": cur.get("weather_code"), "summary": WMO_CODES.get(cur.get("weather_code"), ""),
                        "is_day": cur.get("is_day")},
            "daily": days, "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)"}


def fetch(ds: DataSource) -> Any:
    cfg = ds.config or {}
    if ds.kind == "rss":
        with _client() as c:
            r = c.get(_validate_url(cfg["url"]))
            r.raise_for_status()
        return parse_rss(r.content, int(cfg.get("max_items", 20)))
    if ds.kind == "weather":
        return fetch_weather(cfg)
    if ds.kind == "json_url":
        with _client() as c:
            r = c.get(_validate_url(cfg["url"]), headers=cfg.get("headers") or {})
            r.raise_for_status()
        return r.json()
    if ds.kind == "google_sheet" and cfg.get("api_key"):
        return integrations.fetch_google_sheet_api(cfg)
    if ds.kind == "google_sheet":
        with _client() as c:
            r = c.get(_validate_url(google_sheet_csv_url(cfg["url"])))
            r.raise_for_status()
        return parse_csv(r.text)
    if ds.kind == "powerbi":
        # Power BI "Publish to web" / secure embed URLs are rendered by the player in an iframe.
        return {"embed_url": cfg.get("embed_url")}
    if ds.kind == "push":
        return ds.cached_data  # updated via the inbound push API
    if ds.kind == "quotes":
        # organisation's own quote list, entered in the dashboard: [{"text", "author"}]
        return {"items": [q for q in cfg.get("quotes", []) if isinstance(q, dict) and q.get("text")]}
    if ds.kind in pos.FETCHERS:
        return pos.FETCHERS[ds.kind](cfg)
    if ds.kind in integrations.FETCHERS:
        return integrations.FETCHERS[ds.kind](cfg)
    raise ValueError(f"unknown data source kind {ds.kind}")


def refresh(db: Session, ds: DataSource, force: bool = False) -> DataSource:
    now = datetime.now(timezone.utc)
    if ds.kind == "push":
        return ds
    if not force and ds.cached_at and now - ds.cached_at < timedelta(seconds=max(30, ds.refresh_seconds)):
        return ds
    renewed = integrations.renew_token(ds.kind, ds.config or {}, now)
    if renewed is not None:
        if renewed.get("token_renew_error"):
            log.warning("data source %s: %s", ds.id, renewed["token_renew_error"])
        ds.config = renewed
        db.commit()
    try:
        ds.cached_data = fetch(ds)
        ds.cached_at = now
        ds.last_error = None
    except Exception as exc:
        log.warning("data source %s refresh failed: %s", ds.id, exc)
        ds.last_error = str(exc)[:500]  # keep last good cached_data (offline fallback)
    db.commit()
    return ds


def payload(ds: DataSource) -> dict[str, Any]:
    return {"id": ds.id, "kind": ds.kind, "data": ds.cached_data,
            "fetched_at": ds.cached_at.isoformat() if ds.cached_at else None,
            "stale": bool(ds.last_error), "error": ds.last_error}
