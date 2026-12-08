import json
from pathlib import Path

from signmaster import recommend

LIB = Path(__file__).resolve().parents[1] / "signmaster" / "templates_lib"


def test_library_is_large_valid_and_both_orientations():
    from signmaster.api.content import ELEMENT_TYPES, TOUCH_ACTIONS
    files = list(LIB.glob("*.json"))
    assert len(files) >= 200
    orient = {"portrait": 0, "landscape": 0}
    purposes = set()
    for f in files:
        t = json.loads(f.read_text())
        orient[t["orientation"]] += 1
        purposes.add(t["purpose"])
        ids = set()
        for e in t["document"]["elements"]:
            assert e["type"] in ELEMENT_TYPES, (f.name, e["type"])
            assert e["id"] not in ids, (f.name, e["id"])
            ids.add(e["id"])
            assert e["w"] > 0 and e["h"] > 0
            assert -5 <= e["x"] <= t["width"] and -5 <= e["y"] <= t["height"], (f.name, e["name"])
            for a in e.get("actions") or []:
                assert a["do"] in TOUCH_ACTIONS
                if a.get("target"):
                    assert a["target"] in {x["id"] for x in t["document"]["elements"]}, (f.name, a)
    assert orient["portrait"] >= 90 and orient["landscape"] >= 90
    assert {"menu", "window", "event", "wayfinding", "room", "kpi", "safety", "info", "social"} <= purposes


def test_min_font_scales_with_distance_and_screen():
    near = recommend.min_font_px(2, 55, 1920, 1080)
    far = recommend.min_font_px(8, 55, 1920, 1080)
    big = recommend.min_font_px(8, 98, 1920, 1080)
    assert far > near * 3 and big < far


def test_recommend_filters_by_purpose_and_orientation(admin):
    r = admin.get("/api/v1/templates/recommend", params={"purpose": "menu", "orientation": "portrait", "distance_m": 4}).json()
    assert r["results"] and all(x["purpose"] == "menu" for x in r["results"])
    assert r["results"][0]["orientation"] == "portrait"
    assert r["advice"]["min_text_px"] > 0 and r["advice"]["tips"]
    keys = [x["key"].rsplit("-", 2)[0] for x in r["results"]]
    assert max(keys.count(k) for k in keys) <= 2   # variety
    assert admin.get("/api/v1/templates/recommend", params={"orientation": "diagonal"}).status_code == 422


def test_reasons_do_not_repeat_the_chosen_filters(admin):
    purposes = {p["key"]: p["label"].lower() for p in admin.get("/api/v1/templates/purposes").json()}
    for purpose in ("menu", "event", "info"):
        for orientation in ("landscape", "portrait"):
            for mood in ("calm", "bold", "warm"):
                r = admin.get("/api/v1/templates/recommend", params={"purpose": purpose, "orientation": orientation,
                                                                      "mood": mood, "limit": 8}).json()
                assert r["results"]
                for res in r["results"]:
                    for why in res["reasons"]:
                        low = why.lower()
                        assert mood not in low and orientation not in low and purposes[purpose] not in low, (purpose, orientation, mood, why)


def test_template_list_is_summary_and_doc_fetch(admin):
    lst = admin.get("/api/v1/templates").json()
    assert len(lst) >= 200 and "document" not in lst[0]
    key = lst[0]["key"]
    doc = admin.get(f"/api/v1/templates/doc/{key}").json()
    assert doc["document"]["elements"]
    assert admin.get("/api/v1/templates/doc/nope").status_code == 404
    purposes = admin.get("/api/v1/templates/purposes").json()
    assert any(p["key"] == "menu" and p["count"] > 5 for p in purposes)
    r = admin.post("/api/v1/templates/instantiate", json={"key": key, "name": "From lib"})
    assert r.status_code == 201


def test_design_check_flags_small_text_contrast_and_empty_widgets(admin):
    doc = {"background": {"color": "#ffffff"}, "elements": [
        {"id": "a", "type": "text", "x": 0, "y": 0, "w": 400, "h": 50, "props": {"text": "tiny"}, "style": {"fontSize": 14, "color": "#000"}},
        {"id": "b", "type": "text", "x": 0, "y": 100, "w": 400, "h": 100, "props": {"text": "pale"}, "style": {"fontSize": 80, "color": "#eeeeee"}},
        {"id": "c", "type": "image", "x": 0, "y": 300, "w": 400, "h": 300, "props": {}},
        {"id": "d", "type": "text", "x": 5000, "y": 0, "w": 10, "h": 10, "props": {"text": "lost"}, "style": {"fontSize": 80}},
        {"id": "e", "type": "datavalue", "x": 0, "y": 700, "w": 300, "h": 100, "props": {"datasource_id": 999}, "style": {"fontSize": 80, "color": "#000"}},
    ]}
    r = admin.post("/api/v1/templates/design-check", json={"document": doc, "distance_m": 5}).json()
    by = {}
    for f in r["findings"]:
        by.setdefault(f["id"], []).append(f)
    assert any("hard to read" in f["message"] for f in by["a"])
    assert any("contrast" in f["message"] for f in by["b"])
    assert by["c"][0]["level"] == "tip"
    assert "outside" in by["d"][0]["message"]
    assert by["e"][0]["level"] == "error"
    assert r["findings"][0]["level"] == "error" and r["score"] < 100


def test_contrast_ratio():
    assert recommend.contrast("#000000", "#ffffff") == 21.0
    assert recommend.contrast("#777", "#777") == 1.0
    assert recommend.contrast("linear-gradient(red, blue)", "#fff") is None


def test_qr_tool_svg_png_and_validation(admin):
    r = admin.get("/api/v1/tools/qr", params={"data": "https://example.com", "dark": "#123456"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg") and "#123456" in r.text and "viewBox" in r.text
    r = admin.get("/api/v1/tools/qr", params={"data": "WIFI:T:WPA;S:Guest;P:pw;;", "fmt": "png", "download": "true"})
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n" and "attachment" in r.headers["content-disposition"]
    assert admin.get("/api/v1/tools/qr", params={"data": "x", "dark": "red"}).status_code == 422
    assert admin.get("/api/v1/tools/qr", params={"data": "x" * 2000, "error": "h"}).status_code == 422


def test_device_api_allows_packaged_player_origins(admin, client):
    pre = client.options("/api/v1/device/heartbeat", headers={"Origin": "app://player", "Access-Control-Request-Method": "POST",
                                                              "Access-Control-Request-Headers": "authorization,content-type"})
    assert pre.status_code == 204 and pre.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in pre.headers
    r = client.post("/api/v1/pairing/request", json={}, headers={"Origin": "null"})
    assert r.headers.get("access-control-allow-origin") == "*"
    # Dashboard routes stay same-origin only.
    d = client.get("/api/v1/players", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in d.headers
