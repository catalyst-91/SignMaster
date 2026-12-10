"""Third-party integrations used as widget data sources.

Every fetcher returns plain JSON that a player widget understands:

* calendars (``ical``, ``ms_graph`` calendar paths): ``{"events": [{title, start, end, location, all_day}]}``
* social feeds (``instagram``, ``instagram_business``, ``linkedin``, ``x``, ``youtube``):
  ``{"items": [{platform, id, text, image, video_id, author, posted_at, link}]}``
* tables (``salesforce``, ``ms_graph`` lists/workbooks, ``google_sheet`` with an API key):
  ``{"columns": [...], "rows": [{...}]}``

Credentials stay on the server: players only receive the normalised result. None of these APIs
has been exercised against a live account in this repository's test suite; the normalisers are
tested with recorded response shapes taken from each provider's documentation.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx

USER_AGENT = "SIGNMASTER/0.1 (+self-hosted digital signage)"


def _client() -> httpx.Client:
    return httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def _https(url: str) -> str:
    if not url.startswith(("https://", "http://")):
        raise ValueError("URL must start with https://")
    return url


# --------------------------------------------------------------------------- calendars
def parse_ical(text: str | bytes, days: int = 7, now: datetime | None = None, max_events: int = 50) -> dict[str, Any]:
    """Expand an iCalendar feed (Google Calendar secret/public address, Outlook published calendar,
    Microsoft 365 room calendars) into upcoming event instances, recurring events included."""
    import icalendar
    import recurring_ical_events

    cal = icalendar.Calendar.from_ical(text)
    now = now or datetime.now(timezone.utc)
    start, end = now - timedelta(hours=12), now + timedelta(days=max(1, days))
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        if str(ev.get("STATUS", "")).upper() == "CANCELLED" or str(ev.get("TRANSP", "")).upper() == "TRANSPARENT" and ev.get("X-MICROSOFT-CDO-BUSYSTATUS") == "FREE":
            continue
        s, e = ev.decoded("DTSTART"), ev.decoded("DTEND") if ev.get("DTEND") else None
        all_day = isinstance(s, date) and not isinstance(s, datetime)
        if all_day:
            s_dt = datetime(s.year, s.month, s.day, tzinfo=timezone.utc)
            e_dt = datetime(e.year, e.month, e.day, tzinfo=timezone.utc) if e else s_dt + timedelta(days=1)
        else:
            s_dt = s if s.tzinfo else s.replace(tzinfo=timezone.utc)
            e_dt = (e if e.tzinfo else e.replace(tzinfo=timezone.utc)) if isinstance(e, datetime) else s_dt + timedelta(hours=1)
        if e_dt <= now - timedelta(minutes=1):
            continue
        out.append({"title": str(ev.get("SUMMARY", "")) or "Busy", "location": str(ev.get("LOCATION", "") or ""),
                    "start": s_dt.astimezone(timezone.utc).isoformat(), "end": e_dt.astimezone(timezone.utc).isoformat(),
                    "all_day": all_day})
    out.sort(key=lambda x: x["start"])
    return {"title": str(cal.get("X-WR-CALNAME", "") or ""), "events": out[:max_events]}


def fetch_ical(cfg: dict[str, Any]) -> dict[str, Any]:
    url = str(cfg["url"]).replace("webcal://", "https://", 1)
    with _client() as c:
        r = c.get(_https(url))
        r.raise_for_status()
    return parse_ical(r.content, int(cfg.get("days", 7)), max_events=int(cfg.get("max_events", 50)))


# --------------------------------------------------------------------------- Microsoft 365
def ms_token(cfg: dict[str, Any]) -> str:
    """Client-credentials token for Microsoft Graph (app registration with application permissions,
    e.g. Calendars.Read, Sites.Read.All, Files.Read.All, granted by a tenant admin)."""
    with _client() as c:
        r = c.post(f"https://login.microsoftonline.com/{quote(str(cfg['tenant_id']))}/oauth2/v2.0/token",
                   data={"client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
                         "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"})
        r.raise_for_status()
        return r.json()["access_token"]


def normalise_graph(j: dict[str, Any]) -> dict[str, Any]:
    if isinstance(j.get("values"), list) and j["values"]:  # Excel workbook range (usedRange / range(address=...))
        header = [str(h) for h in j["values"][0]]
        return {"columns": header, "rows": [dict(zip(header, r)) for r in j["values"][1:]]}
    items = j.get("value")
    if isinstance(items, list):
        if items and "start" in items[0] and "subject" in items[0]:  # calendar events / calendarView
            evs = []
            for e in items:
                def dt(x: dict[str, Any]) -> str:
                    v = datetime.fromisoformat(str(x["dateTime"])[:19])
                    return v.replace(tzinfo=timezone.utc).isoformat() if (x.get("timeZone") or "UTC") == "UTC" else v.isoformat()
                evs.append({"title": e.get("subject") or "Busy", "location": (e.get("location") or {}).get("displayName", ""),
                            "start": dt(e["start"]), "end": dt(e["end"]), "all_day": bool(e.get("isAllDay"))})
            return {"events": evs}
        rows = [dict(i.get("fields") or {k: v for k, v in i.items() if not k.startswith("@")}) for i in items]  # SharePoint list items
        for r in rows:
            for k in [k for k in r if k.startswith("@") or k.endswith("LookupId") or k in ("_UIVersionString", "Edit", "LinkTitleNoMenu", "LinkTitle", "ItemChildCount", "FolderChildCount", "_ComplianceFlags", "_ComplianceTag", "_ComplianceTagWrittenTime", "_ComplianceTagUserId", "AppAuthorLookupId", "AppEditorLookupId")]:
                r.pop(k, None)
        cols = list(dict.fromkeys(k for r in rows for k in r))
        return {"columns": cols, "rows": rows}
    return j


def fetch_ms_graph(cfg: dict[str, Any]) -> dict[str, Any]:
    path = str(cfg["path"]).strip()
    if not path.startswith("/"):
        raise ValueError("Graph path must start with /, e.g. /users/room@contoso.com/calendarView")
    params: dict[str, Any] = dict(cfg.get("params") or {})
    if "calendarView" in path and "startDateTime" not in params:
        now = datetime.now(timezone.utc)
        params.update({"startDateTime": now.isoformat(), "endDateTime": (now + timedelta(days=int(cfg.get("days", 7)))).isoformat(),
                       "$orderby": "start/dateTime", "$top": 50})
    with _client() as c:
        r = c.get("https://graph.microsoft.com/v1.0" + path, params=params,
                  headers={"Authorization": f"Bearer {ms_token(cfg)}", "Prefer": 'outlook.timezone="UTC"'})
        r.raise_for_status()
    return normalise_graph(r.json())


# --------------------------------------------------------------------------- Google
def fetch_google_sheet_api(cfg: dict[str, Any]) -> dict[str, Any]:
    """Google Sheets API v4 with an API key (sheet shared as 'anyone with the link can view')."""
    sid = cfg["spreadsheet_id"] if "spreadsheet_id" in cfg else str(cfg["url"]).split("/spreadsheets/d/")[1].split("/")[0]
    rng = cfg.get("range") or "A1:Z1000"
    with _client() as c:
        r = c.get(f"https://sheets.googleapis.com/v4/spreadsheets/{quote(sid)}/values/{quote(rng)}", params={"key": cfg["api_key"]})
        r.raise_for_status()
    return normalise_graph({"values": r.json().get("values", [])})


# --------------------------------------------------------------------------- Salesforce
def normalise_soql(j: dict[str, Any]) -> dict[str, Any]:
    def flat(rec: dict[str, Any], prefix: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in rec.items():
            if k == "attributes":
                continue
            if isinstance(v, dict):
                out.update(flat(v, f"{prefix}{k}."))
            else:
                out[prefix + k] = v
        return out
    rows = [flat(r) for r in j.get("records", [])]
    return {"columns": list(dict.fromkeys(k for r in rows for k in r)), "rows": rows, "total": j.get("totalSize", len(rows))}


def fetch_salesforce(cfg: dict[str, Any]) -> dict[str, Any]:
    """SOQL query through a Salesforce connected app using the OAuth client-credentials flow
    (enable it on the connected app and assign a run-as user)."""
    domain = _https(str(cfg["my_domain"]).rstrip("/"))
    with _client() as c:
        tok = c.post(domain + "/services/oauth2/token", data={"grant_type": "client_credentials",
                                                              "client_id": cfg["client_id"], "client_secret": cfg["client_secret"]})
        tok.raise_for_status()
        t = tok.json()
        r = c.get(f"{t.get('instance_url', domain)}/services/data/{cfg.get('api_version', 'v61.0')}/query",
                  params={"q": cfg["soql"]}, headers={"Authorization": f"Bearer {t['access_token']}"})
        r.raise_for_status()
    return normalise_soql(r.json())


# --------------------------------------------------------------------------- social
def normalise_instagram(j: dict[str, Any], username: str = "") -> dict[str, Any]:
    items = []
    for m in j.get("data", []):
        kind = m.get("media_type")
        items.append({"platform": "instagram", "id": m.get("id"), "text": m.get("caption") or "",
                      "image": m.get("thumbnail_url") if kind == "VIDEO" else m.get("media_url"),
                      "author": "@" + (m.get("username") or username).lstrip("@") if (m.get("username") or username) else "",
                      "posted_at": m.get("timestamp"), "link": m.get("permalink")})
    return {"items": items}


def fetch_instagram(cfg: dict[str, Any], business: bool) -> dict[str, Any]:
    """Instagram professional (Business or Creator) accounts.

    ``instagram`` uses Instagram API with Instagram Login (graph.instagram.com, long-lived user token).
    ``instagram_business`` uses Instagram API with Facebook Login (graph.facebook.com, IG user id +
    Page token). Meta retired API access to personal accounts in December 2024."""
    fields = "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,username"
    limit = int(cfg.get("max_items", 12))
    if business:
        url = f"https://graph.facebook.com/{cfg.get('api_version', 'v21.0')}/{quote(str(cfg['ig_user_id']))}/media"
    else:
        url = "https://graph.instagram.com/me/media"
    with _client() as c:
        r = c.get(url, params={"fields": fields, "limit": limit, "access_token": cfg["access_token"]})
        r.raise_for_status()
    return normalise_instagram(r.json(), cfg.get("username", ""))


def normalise_linkedin(j: dict[str, Any], author: str = "") -> dict[str, Any]:
    items = []
    for p in j.get("elements", []):
        if p.get("lifecycleState") not in (None, "PUBLISHED"):
            continue
        ts = p.get("publishedAt") or p.get("createdAt")
        items.append({"platform": "linkedin", "id": p.get("id"), "text": p.get("commentary") or "",
                      "image": None, "author": author,
                      "posted_at": datetime.fromtimestamp(ts / 1000, timezone.utc).isoformat() if ts else None,
                      "link": f"https://www.linkedin.com/feed/update/{p.get('id')}" if p.get("id") else None})
    return {"items": items}


def fetch_linkedin(cfg: dict[str, Any]) -> dict[str, Any]:
    """Organisation posts through the LinkedIn Posts API (needs Community Management API access and
    an access token with r_organization_social for a page admin)."""
    org = str(cfg["organization_id"])
    urn = org if org.startswith("urn:") else f"urn:li:organization:{org}"
    with _client() as c:
        r = c.get(f"https://api.linkedin.com/rest/posts?author={quote(urn)}&q=author&count={int(cfg.get('max_items', 10))}&sortBy=LAST_MODIFIED",
                  headers={"Authorization": f"Bearer {cfg['access_token']}", "LinkedIn-Version": cfg.get("api_version", "202411"),
                           "X-Restli-Protocol-Version": "2.0.0"})
        r.raise_for_status()
    return normalise_linkedin(r.json(), cfg.get("display_name", ""))


def normalise_x(j: dict[str, Any], username: str = "") -> dict[str, Any]:
    media = {m["media_key"]: m for m in (j.get("includes") or {}).get("media", [])}
    items = []
    for t in j.get("data", []):
        keys = (t.get("attachments") or {}).get("media_keys") or []
        m = media.get(keys[0]) if keys else None
        items.append({"platform": "x", "id": t.get("id"), "text": t.get("text", ""),
                      "image": (m or {}).get("url") or (m or {}).get("preview_image_url"),
                      "author": f"@{username}" if username else "", "posted_at": t.get("created_at"),
                      "link": f"https://x.com/{username or 'i'}/status/{t.get('id')}"})
    return {"items": items}


def fetch_x(cfg: dict[str, Any]) -> dict[str, Any]:
    """Recent posts from one account via the X API v2 (bearer token; reading posts needs a paid
    API tier)."""
    h = {"Authorization": f"Bearer {cfg['bearer_token']}"}
    user = str(cfg["username"]).lstrip("@")
    with _client() as c:
        uid = cfg.get("user_id")
        if not uid:
            u = c.get(f"https://api.x.com/2/users/by/username/{quote(user)}", headers=h)
            u.raise_for_status()
            uid = u.json()["data"]["id"]
        r = c.get(f"https://api.x.com/2/users/{uid}/tweets", headers=h, params={
            "max_results": max(5, min(100, int(cfg.get("max_items", 10)))), "exclude": "replies,retweets",
            "tweet.fields": "created_at,attachments", "expansions": "attachments.media_keys", "media.fields": "url,preview_image_url"})
        r.raise_for_status()
    return normalise_x(r.json(), user)


def normalise_youtube_feed(content: bytes | str) -> dict[str, Any]:
    import feedparser
    feed = feedparser.parse(content)
    items = []
    for e in feed.entries:
        vid = e.get("yt_videoid") or str(e.get("id", "")).split(":")[-1]
        thumb = (e.get("media_thumbnail") or [{}])[0].get("url")
        items.append({"platform": "youtube", "id": vid, "video_id": vid, "text": e.get("title", ""),
                      "image": thumb or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", "author": e.get("author", ""),
                      "posted_at": e.get("published"), "link": e.get("link")})
    return {"title": feed.feed.get("title", ""), "items": items}


def fetch_youtube(cfg: dict[str, Any]) -> dict[str, Any]:
    """Latest uploads of a channel or a playlist. Uses the public RSS feed (no key, newest 15);
    with ``api_key`` it uses the YouTube Data API v3 instead and accepts a @handle."""
    with _client() as c:
        if cfg.get("api_key"):
            key = cfg["api_key"]
            pl = cfg.get("playlist_id")
            if not pl:
                q = {"forHandle": cfg["handle"]} if cfg.get("handle") else {"id": cfg["channel_id"]}
                ch = c.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "contentDetails,snippet", "key": key, **q})
                ch.raise_for_status()
                pl = ch.json()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
            r = c.get("https://www.googleapis.com/youtube/v3/playlistItems",
                      params={"part": "snippet,contentDetails", "playlistId": pl, "maxResults": int(cfg.get("max_items", 10)), "key": key})
            r.raise_for_status()
            items = []
            for it in r.json().get("items", []):
                sn = it["snippet"]
                vid = it["contentDetails"]["videoId"]
                items.append({"platform": "youtube", "id": vid, "video_id": vid, "text": sn.get("title", ""),
                              "image": ((sn.get("thumbnails") or {}).get("high") or {}).get("url"), "author": sn.get("channelTitle", ""),
                              "posted_at": it["contentDetails"].get("videoPublishedAt"), "link": f"https://www.youtube.com/watch?v={vid}"})
            return {"items": items}
        q = f"playlist_id={quote(cfg['playlist_id'])}" if cfg.get("playlist_id") else f"channel_id={quote(cfg['channel_id'])}"
        r = c.get(f"https://www.youtube.com/feeds/videos.xml?{q}")
        r.raise_for_status()
    return normalise_youtube_feed(r.content)


FETCHERS = {
    "ical": fetch_ical,
    "ms_graph": fetch_ms_graph,
    "salesforce": fetch_salesforce,
    "instagram": lambda cfg: fetch_instagram(cfg, business=False),
    "instagram_business": lambda cfg: fetch_instagram(cfg, business=True),
    "linkedin": fetch_linkedin,
    "x": fetch_x,
    "youtube": fetch_youtube,
}

# ---------------------------------------------------------------- token renewal
# Long-lived social tokens expire (Instagram and LinkedIn: about 60 days). Before each fetch the
# data source asks renew_token(); when a token is close to expiring it is exchanged for a new one
# and the caller saves the updated config (encrypted at rest). Failed attempts are recorded in
# token_renew_error and retried after RENEW_RETRY, so a bad token doesn't hit the API every refresh.
RENEW_BEFORE = timedelta(days=15)
RENEW_UNKNOWN_AGE = timedelta(days=7)
RENEW_RETRY = timedelta(hours=12)


def _parse_dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _renew_due(cfg: dict[str, Any], now: datetime) -> bool:
    last_try = _parse_dt(cfg.get("token_renew_attempt_at"))
    if cfg.get("token_renew_error") and last_try and now - last_try < RENEW_RETRY:
        return False
    expires = _parse_dt(cfg.get("token_expires_at"))
    if expires:
        return expires - now <= RENEW_BEFORE
    renewed = _parse_dt(cfg.get("token_renewed_at"))
    return renewed is None or now - renewed >= RENEW_UNKNOWN_AGE


def _renew_instagram(cfg: dict[str, Any]) -> dict[str, Any]:
    # Instagram API with Instagram Login. The token must be at least 24 hours old and still valid.
    with _client() as c:
        r = c.get("https://graph.instagram.com/refresh_access_token",
                  params={"grant_type": "ig_refresh_token", "access_token": cfg["access_token"]})
        r.raise_for_status()
    j = r.json()
    return {"access_token": j["access_token"], "expires_in": int(j.get("expires_in") or 0)}


def _renew_linkedin(cfg: dict[str, Any]) -> dict[str, Any]:
    # Programmatic refresh tokens are available to apps LinkedIn has approved for them.
    with _client() as c:
        r = c.post("https://www.linkedin.com/oauth/v2/accessToken", data={
            "grant_type": "refresh_token", "refresh_token": cfg["refresh_token"],
            "client_id": cfg["client_id"], "client_secret": cfg["client_secret"]})
        r.raise_for_status()
    j = r.json()
    out = {"access_token": j["access_token"], "expires_in": int(j.get("expires_in") or 0)}
    if j.get("refresh_token"):
        out["refresh_token"] = j["refresh_token"]
    if j.get("refresh_token_expires_in"):
        out["refresh_token_expires_in"] = int(j["refresh_token_expires_in"])
    return out


def _can_renew(kind: str, cfg: dict[str, Any]) -> bool:
    if kind == "instagram":
        return bool(cfg.get("access_token"))
    if kind == "linkedin":
        return all(cfg.get(k) for k in ("refresh_token", "client_id", "client_secret"))
    return False  # Instagram Business uses Page tokens, which don't expire


RENEWERS = {"instagram": _renew_instagram, "linkedin": _renew_linkedin}


def renew_token(kind: str, cfg: dict[str, Any], now: datetime | None = None) -> dict[str, Any] | None:
    """Returns an updated config when a renewal was attempted (successful or not), else None."""
    now = now or datetime.now(timezone.utc)
    if kind not in RENEWERS or not _can_renew(kind, cfg) or not _renew_due(cfg, now):
        return None
    new = dict(cfg)
    new["token_renew_attempt_at"] = now.isoformat()
    try:
        got = RENEWERS[kind](cfg)
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200] if exc.response is not None else ""
        new["token_renew_error"] = f"Token renewal failed ({exc.response.status_code}): {detail}".strip()
        return new
    except Exception as exc:  # network errors and unexpected responses
        new["token_renew_error"] = f"Token renewal failed: {exc}"[:300]
        return new
    new["access_token"] = got["access_token"]
    new["token_renewed_at"] = now.isoformat()
    new.pop("token_renew_error", None)
    if got.get("expires_in"):
        new["token_expires_at"] = (now + timedelta(seconds=got["expires_in"])).isoformat()
    if got.get("refresh_token"):
        new["refresh_token"] = got["refresh_token"]
    if got.get("refresh_token_expires_in"):
        new["refresh_token_expires_at"] = (now + timedelta(seconds=got["refresh_token_expires_in"])).isoformat()
    return new


# Config keys that are secrets: never returned to the dashboard after saving, encrypted at rest.
from .secretbox import SECRET_KEYS  # noqa: E402, F401  (re-exported: other modules import it from here)
