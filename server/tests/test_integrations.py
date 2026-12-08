from datetime import datetime, timezone

from signmaster import integrations as ig

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
X-WR-CALNAME:Boardroom
BEGIN:VEVENT
UID:1
DTSTART:20261208T230000Z
DTEND:20261209T000000Z
SUMMARY:Weekly sync
LOCATION:Boardroom
RRULE:FREQ=DAILY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20261210
DTEND;VALUE=DATE:20261211
SUMMARY:Office closed
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART:20261201T010000Z
DTEND:20261201T020000Z
SUMMARY:Past
END:VEVENT
END:VCALENDAR
"""


def test_ical_expands_recurrence_and_all_day():
    now = datetime(2026, 12, 8, 22, 0, tzinfo=timezone.utc)
    d = ig.parse_ical(ICS, days=7, now=now)
    titles = [e["title"] for e in d["events"]]
    assert d["title"] == "Boardroom"
    assert titles.count("Weekly sync") == 3 and "Office closed" in titles and "Past" not in titles
    assert d["events"][0]["start"].startswith("2026-12-08T23:00")
    assert next(e for e in d["events"] if e["title"] == "Office closed")["all_day"] is True


def test_graph_normalisers():
    wb = ig.normalise_graph({"values": [["Name", "Sales"], ["Ana", 12], ["Bo", 9]]})
    assert wb == {"columns": ["Name", "Sales"], "rows": [{"Name": "Ana", "Sales": 12}, {"Name": "Bo", "Sales": 9}]}
    lst = ig.normalise_graph({"value": [{"id": "1", "fields": {"@odata.etag": "x", "Title": "Menu", "Price": 5, "AuthorLookupId": "3"}}]})
    assert lst["rows"] == [{"Title": "Menu", "Price": 5}]
    cal = ig.normalise_graph({"value": [{"subject": "Interview", "isAllDay": False, "location": {"displayName": "Room 2"},
                                         "start": {"dateTime": "2026-12-08T01:00:00.0000000", "timeZone": "UTC"},
                                         "end": {"dateTime": "2026-12-08T02:00:00.0000000", "timeZone": "UTC"}}]})
    assert cal["events"][0]["title"] == "Interview" and cal["events"][0]["start"] == "2026-12-08T01:00:00+00:00"


def test_salesforce_flattens_records():
    j = {"totalSize": 1, "records": [{"attributes": {"type": "Opportunity"}, "Name": "Big deal", "Amount": 50000,
                                       "Owner": {"attributes": {}, "Name": "Sam"}}]}
    out = ig.normalise_soql(j)
    assert out["rows"] == [{"Name": "Big deal", "Amount": 50000, "Owner.Name": "Sam"}] and out["total"] == 1


def test_social_normalisers():
    insta = ig.normalise_instagram({"data": [
        {"id": "1", "caption": "New menu!", "media_type": "IMAGE", "media_url": "https://cdn/1.jpg", "username": "cafe",
         "timestamp": "2026-12-01T00:00:00+0000", "permalink": "https://instagram.com/p/1"},
        {"id": "2", "media_type": "VIDEO", "media_url": "https://cdn/2.mp4", "thumbnail_url": "https://cdn/2.jpg"}]})
    assert insta["items"][0]["author"] == "@cafe" and insta["items"][1]["image"] == "https://cdn/2.jpg"
    li = ig.normalise_linkedin({"elements": [{"id": "urn:li:share:9", "commentary": "We're hiring", "publishedAt": 1764547200000,
                                               "lifecycleState": "PUBLISHED"}, {"id": "x", "lifecycleState": "DRAFT"}]}, "Acme")
    assert len(li["items"]) == 1 and li["items"][0]["text"] == "We're hiring" and li["items"][0]["posted_at"].startswith("2025-12-01")
    x = ig.normalise_x({"data": [{"id": "5", "text": "Hello", "created_at": "2026-12-01T00:00:00Z", "attachments": {"media_keys": ["m1"]}}],
                        "includes": {"media": [{"media_key": "m1", "url": "https://pbs/1.jpg"}]}}, "acme")
    assert x["items"][0]["image"] == "https://pbs/1.jpg" and x["items"][0]["link"] == "https://x.com/acme/status/5"
    yt = ig.normalise_youtube_feed(b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"><title>Acme</title><entry><id>yt:video:abc123</id><yt:videoId>abc123</yt:videoId>
      <title>Launch</title><author><name>Acme</name></author><published>2026-12-01T00:00:00+00:00</published></entry></feed>""")
    assert yt["items"][0]["video_id"] == "abc123" and yt["items"][0]["text"] == "Launch"


def test_datasource_secrets_are_masked(admin):
    r = admin.post("/api/v1/datasources", json={"name": "IG", "kind": "instagram", "config": {"access_token": "secret-token", "username": "cafe"}})
    assert r.status_code == 201, r.text
    assert r.json()["config"]["access_token"] == "********"
    dsid = r.json()["id"]
    # saving the masked value keeps the stored secret
    admin.put(f"/api/v1/datasources/{dsid}", json={"name": "IG2", "kind": "instagram", "config": r.json()["config"]})
    from signmaster.db import session_scope
    from signmaster.models import DataSource
    with session_scope() as db:
        assert db.get(DataSource, dsid).config["access_token"] == "secret-token"
    assert admin.post("/api/v1/datasources", json={"name": "Y", "kind": "youtube", "config": {}}).status_code == 422
    assert admin.post("/api/v1/datasources", json={"name": "Q", "kind": "quotes", "config": {"quotes": [{"text": "Hi"}]}}).status_code == 201
