from signmaster.datasources import google_sheet_csv_url, parse_csv, parse_rss

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Demo</title>
<item><title>First headline</title><link>https://e.com/1</link><description>Body 1</description></item>
<item><title>Second headline</title><link>https://e.com/2</link></item></channel></rss>"""


def test_parse_rss():
    d = parse_rss(RSS)
    assert d["title"] == "Demo" and [i["title"] for i in d["items"]] == ["First headline", "Second headline"]


def test_parse_csv():
    d = parse_csv("Task,Owner\nFix lift,Sam\nOrder stock,Alex\n")
    assert d["columns"] == ["Task", "Owner"] and d["rows"][1] == {"Task": "Order stock", "Owner": "Alex"}


def test_google_sheet_url_conversion():
    u = "https://docs.google.com/spreadsheets/d/ABC123/edit#gid=42"
    assert google_sheet_csv_url(u) == "https://docs.google.com/spreadsheets/d/ABC123/export?format=csv&gid=42"
    pub = "https://docs.google.com/spreadsheets/d/e/XYZ/pub?output=csv"
    assert google_sheet_csv_url(pub) == pub


def test_datasource_validation(admin):
    assert admin.post("/api/v1/datasources", json={"name": "w", "kind": "weather", "config": {}}).status_code == 422
    assert admin.post("/api/v1/datasources", json={"name": "x", "kind": "nope", "config": {}}).status_code == 422
    r = admin.post("/api/v1/datasources", json={"name": "w", "kind": "weather", "config": {"latitude": -27.47, "longitude": 153.03}})
    assert r.status_code == 201


def test_failed_refresh_keeps_last_good_data(admin, monkeypatch):
    from signmaster import datasources
    from signmaster.db import session_scope
    from signmaster.models import DataSource
    ds = admin.post("/api/v1/datasources", json={"name": "n", "kind": "rss", "config": {"url": "https://example.invalid/rss"}}).json()
    monkeypatch.setattr(datasources, "fetch", lambda d: {"items": [{"title": "cached"}]})
    with session_scope() as db:
        datasources.refresh(db, db.get(DataSource, ds["id"]), force=True)

    def boom(d):
        raise RuntimeError("network down")
    monkeypatch.setattr(datasources, "fetch", boom)
    with session_scope() as db:
        d = datasources.refresh(db, db.get(DataSource, ds["id"]), force=True)
        p = datasources.payload(d)
    assert p["data"]["items"][0]["title"] == "cached" and p["stale"] and "network down" in p["error"]
