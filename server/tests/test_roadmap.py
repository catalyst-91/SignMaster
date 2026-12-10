"""Optional feature groups: flag isolation, advertiser rules in manifests, content rules, the kill
switch, reliability (stagger, hot-swap, outage grouping), proof of play, analytics, audience,
polls, requests and photo wall, building events, drivers and content checks."""
import struct
from datetime import date, datetime, timedelta, timezone

from conftest import dev, login_as, make_user, pair_player, png_bytes, upload_png

from signmaster import checks, drivers, insights, proof, roadmap


def on(c, *names):
    for n in names:
        assert c.put(f"/api/v1/system/features/{n}", json={"enabled": True}).status_code == 200


def manifest(c, tok):
    return c.get("/api/v1/device/manifest", headers=dev(tok)).json()


def playlist(c, items):
    r = c.post("/api/v1/playlists", json={"name": "Ads loop", "items": [{"item_type": "media", "media_id": m, "duration_ms": 10000} for m in items]})
    assert r.status_code in (200, 201), r.text
    return r.json()


def schedule(c, pid, player_id):
    r = c.post("/api/v1/schedules", json={"name": "Ads", "content_type": "playlist", "playlist_id": pid, "start_date": "2026-01-01",
                                          "player_ids": [player_id]})
    assert r.status_code == 201, r.text


def test_everything_is_off_by_default_and_hidden(admin):
    for path in ("/api/v1/rules/meta", "/api/v1/compliance/rules", "/api/v1/reliability", "/api/v1/insights/proof/verify",
                 "/api/v1/audience/summary", "/api/v1/polls", "/api/v1/requests"):
        assert admin.get(path).status_code == 404, path
    pid, tok = pair_player(admin, "Lobby")
    m = manifest(admin, tok)
    assert "reliability" not in m["player"] and "rules_report" not in m
    # turning features on and off again leaves an unrelated player's manifest exactly as it was
    before = m["version"]
    on(admin, "ad_rules", "compliance", "reliability", "insights", "languages")
    for n in ("ad_rules", "compliance", "reliability", "insights", "languages"):
        admin.put(f"/api/v1/system/features/{n}", json={"enabled": False})
    assert manifest(admin, tok)["version"] == before


def test_competitors_are_separated_and_share_of_voice_met_in_the_manifest(admin):
    on(admin, "ad_rules")
    ids = [upload_png(admin, f"ad{i}.png", (i * 40, 10, 10))["id"] for i in range(5)]
    meta = [{"advertiser": "Coke", "category": "cola", "share": 40}, {"advertiser": "Pepsi", "category": "cola"}, {}, {}, {}]
    for mid, mt in zip(ids, meta):
        assert admin.put(f"/api/v1/rules/meta/media:{mid}", json=mt).status_code == 200
    pl = playlist(admin, ids)
    player_id, tok = pair_player(admin, "Bar TV")
    schedule(admin, pl["id"], player_id)
    items = manifest(admin, tok)["playlists"][str(pl["id"])]["items"]
    refs = [it["ref"] for it in items]
    coke_ms = sum(it["duration_ms"] for it in items if it["ref"] == ids[0])
    assert abs(coke_ms * 100 / sum(it["duration_ms"] for it in items) - 40) <= 6
    assert len({it["id"] for it in items}) == len(items)  # repeats got their own ids
    n = len(refs)
    for i in range(n):  # Coke and Pepsi never back to back, including where the loop restarts
        assert {refs[i], refs[(i + 1) % n]} != {ids[0], ids[1]}
    prev = admin.get(f"/api/v1/rules/playlists/{pl['id']}").json()
    assert prev["achieved"]["Coke"]["share"] >= 34


def test_reservations_refuse_overbooking(admin):
    on(admin, "ad_rules")
    body = {"advertiser": "Acme", "share": 70, "start_date": "2027-01-01", "end_date": "2027-01-31", "player_ids": ["p1"]}
    assert admin.post("/api/v1/rules/reservations", json=body).status_code == 201
    r = admin.post("/api/v1/rules/reservations", json={**body, "advertiser": "Globex", "share": 40, "start_date": "2027-01-20", "end_date": "2027-02-10"})
    assert r.status_code == 409 and "70%" in str(r.json())
    ok = admin.post("/api/v1/rules/reservations", json={**body, "advertiser": "Globex", "share": 30})
    assert ok.status_code == 201
    days = admin.get("/api/v1/rules/availability", params={"player_id": "p1", "start": "2027-01-31", "end": "2027-02-01"}).json()
    assert days[0]["free"] == 0 and days[1]["free"] == 100


def test_plain_language_scheduling_needs_confirmation(admin):
    on(admin, "ad_rules")
    m = upload_png(admin)
    admin.post("/api/v1/playlists", json={"name": "Summer menu", "items": [{"item_type": "media", "media_id": m["id"]}]})
    pid, _ = pair_player(admin, "Foyer TV")
    p = admin.post("/api/v1/rules/parse", json={"text": "Show Summer Menu on Foyer TV weekdays 7am to 11am until 31 March"}).json()
    assert p["ok"] and p["targets"] == [f"player:{pid}"] and p["days"] == "12345"
    assert admin.get("/api/v1/schedules").json() == [] or all(s["name"] != p["summary"] for s in admin.get("/api/v1/schedules").json())
    s = admin.post("/api/v1/rules/parse/confirm", json={"proposal": p}).json()
    assert s["days_of_week"] == "01234" and s["start_time"] == "07:00" and s["end_time"] == "11:00"
    bad = admin.post("/api/v1/rules/parse/confirm", json={"proposal": {"content": None, "targets": []}})
    assert bad.status_code == 422


def test_place_and_time_rules_travel_with_items(admin):
    on(admin, "compliance")
    site = admin.post("/api/v1/sites", json={"name": "Near school", "timezone": "Australia/Brisbane"}).json()
    admin.put(f"/api/v1/sites/{site['id']}", json={"name": "Near school", "timezone": "Australia/Brisbane", "options": {"tags": ["near_school"]}})
    m = upload_png(admin)
    assert admin.put(f"/api/v1/compliance/meta/media:{m['id']}", json={"flags": ["alcohol"], "provenance": {"source": "Agency upload", "ai_generated": False}}).status_code == 200
    rules_body = [{"flags": ["alcohol"], "site_tags": ["near_school"], "hours": ["07:00", "17:00"], "days": "12345"}]
    assert admin.put("/api/v1/compliance/rules", json=rules_body).status_code == 200
    assert admin.put("/api/v1/compliance/rules", json=[{"flags": ["nonsense"]}]).status_code == 422
    pl = playlist(admin, [m["id"]])
    pid, tok = pair_player(admin, "School-side TV")
    admin.patch(f"/api/v1/players/{pid}", json={"site_id": site["id"]})
    schedule(admin, pl["id"], pid)
    it = manifest(admin, tok)["playlists"][str(pl["id"])]["items"][0]
    assert it["blocked"][0]["hours"] == ["07:00", "17:00"] and it["blocked"][0]["days"] == "12345"
    other, otok = pair_player(admin, "City TV")
    schedule(admin, pl["id"], other)
    assert "blocked" not in manifest(admin, otok)["playlists"][str(pl["id"])]["items"][0]
    prov = admin.get("/api/v1/compliance/provenance").json()
    assert prov[0]["source"] == "Agency upload" and prov[0]["sha256"]


def test_kill_switch_blanks_chosen_screens_without_any_feature_on(admin):
    pid, tok = pair_player(admin, "Window")
    other, otok = pair_player(admin, "Back office")
    r = admin.post("/api/v1/kill-switch", json={"scope": "players", "target_ids": [pid], "reason": "Wrong price on air"})
    assert r.status_code == 201
    hb = admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={}).json()
    assert [b["level"] for b in hb["emergency"]] == ["blank"]
    assert admin.post("/api/v1/device/heartbeat", headers=dev(otok), json={}).json()["emergency"] == []
    assert admin.post(r.json()["clear"]).status_code == 200
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={}).json()["emergency"] == []
    make_user(admin, "viewer1", "viewer")
    login_as(admin, "viewer1", "Passw0rdLong")
    assert admin.post("/api/v1/kill-switch", json={"scope": "all", "reason": "x" * 5}).status_code == 403


def test_reliability_block_and_stagger_spread(admin):
    on(admin, "reliability")
    pid, tok = pair_player(admin, "Menu 1")
    rel = manifest(admin, tok)["player"]["reliability"]
    assert rel["stagger_s"] == 120 and rel["quarantine"]["enabled"] and rel["deadman_hours"] == 0
    assert rel["stagger_delay_s"] == roadmap.stagger_delay(pid, 120)
    admin.put("/api/v1/reliability", json={"pixel_shift": {"enabled": True, "px": 3}, "deadman_hours": 48})
    rel = manifest(admin, tok)["player"]["reliability"]
    assert rel["pixel_shift"]["enabled"] and rel["pixel_shift"]["px"] == 3 and rel["deadman_hours"] == 48
    assert admin.put("/api/v1/reliability", json={"bogus": 1}).status_code == 422
    delays = [roadmap.stagger_delay(f"player-{i}", 120) for i in range(200)]
    assert roadmap.stagger_delay("player-7", 120) == delays[7]  # the same every time
    assert min(delays) >= 0 and max(delays) <= 120 and len(set(delays)) > 60  # spread across the window


def test_hot_swap_spare_takes_over_and_hands_back(admin):
    from signmaster.db import SessionLocal
    from signmaster.models import Player
    on(admin, "reliability")
    site = admin.post("/api/v1/sites", json={"name": "Mall", "timezone": "Australia/Brisbane"}).json()
    main_id, mtok = pair_player(admin, "Main entrance")
    spare_id, stok = pair_player(admin, "Spare")
    for p in (main_id, spare_id):
        admin.patch(f"/api/v1/players/{p}", json={"site_id": site["id"]})
    admin.patch(f"/api/v1/players/{spare_id}", json={"options": {"spare": True}})
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.get(Player, main_id).last_heartbeat_at = now - timedelta(minutes=10)
        db.get(Player, spare_id).last_heartbeat_at = now
        db.commit()
        changes = roadmap.hot_swap_tick(db, now)
    assert changes == [{"spare": spare_id, "covers": main_id}]
    assert manifest(admin, stok)["player"]["standing_in_for"] == main_id
    with SessionLocal() as db:
        assert roadmap.hot_swap_tick(db, now) == []  # no churn while it's covering
        db.get(Player, main_id).last_heartbeat_at = now
        db.commit()
        assert roadmap.hot_swap_tick(db, now) == [{"spare": spare_id, "released": main_id}]
    assert "standing_in_for" not in manifest(admin, stok)["player"]


def test_outage_grouping():
    class P:
        def __init__(self, i, site):
            self.id, self.site_id, self.name = f"p{i}", site, f"Screen {i}"
    ps = [P(i, 1) for i in range(4)] + [P(9, 2), P(10, None), P(11, None), P(12, None)]
    groups, singles = roadmap.group_offline(ps, 3)
    assert list(groups) == [1] and len(groups[1]) == 4
    assert {p.id for p in singles} == {"p9", "p10", "p11", "p12"}  # unassigned screens are never grouped


def _play(db, pid, when, mid=1, ms=10000):
    from signmaster.models import PlaybackEvent
    e = PlaybackEvent(player_id=pid, content_type="media", media_id=mid, started_at=when, duration_ms=ms, completed=True)
    db.add(e)
    db.flush()
    return e


def test_proof_of_play_chain_detects_tampering(admin):
    from signmaster.db import SessionLocal
    on(admin, "insights")
    pid, _ = pair_player(admin, "Proof TV")
    d0 = datetime(2026, 11, 1, 9, tzinfo=timezone.utc)
    with SessionLocal() as db:
        evs = [_play(db, pid, d0 + timedelta(days=d, minutes=i), mid=i % 3 + 1) for d in range(3) for i in range(5)]
        db.commit()
        target = evs[7].id
    r = admin.post("/api/v1/insights/proof/seal", params={"until": "2026-11-03"}).json()
    assert r["ok"] and r["days"] == 3 and r["records"] == 15
    rc = admin.get(f"/api/v1/insights/proof/receipt/{target}").json()
    assert rc["valid"] and rc["day"] == "2026-11-02"
    assert proof.check_receipt({**rc, "record": "0" * 64}) is False
    with SessionLocal() as db:
        from signmaster.models import PlaybackEvent
        db.get(PlaybackEvent, target).duration_ms = 99999  # someone edits a sealed play
        db.commit()
    v = admin.get("/api/v1/insights/proof/verify").json()
    assert not v["ok"] and v["day"] == "2026-11-02"


def test_anomalies_roi_what_if_and_optimiser_math():
    flat = [10.0] * 20 + [40.0] + [10.0] * 3
    found = insights.anomalies(flat)
    assert [a["index"] for a in found] == [20] and found[0]["direction"] == "up"
    r = insights.roi(screens=10, hardware_cost=1000, monthly_running=20, months=36, revenue_per_month=1500)
    assert r["total_cost"] == 10 * 1000 + 36 * 200 and r["payback_months"] == round(10000 / 1300, 1)
    w = insights.what_if_share({"A": 60, "B": 30}, {"B": 50})
    assert w["overbooked"] and w["sold"] == 110
    res = insights.optimise([insights.Arm("a", 1000, 100), insights.Arm("b", 1000, 20), insights.Arm("c", 200, 0)], seed=1)
    assert res["best"] == "a" and abs(sum(res["weights"].values()) - 100) < 0.5
    assert all(5 <= v <= 60 for v in res["weights"].values())  # within the venue's floor and cap


def test_audience_counts_only_and_simulator(admin):
    on(admin, "audience")
    pid, tok = pair_player(admin, "Atrium")
    assert admin.post("/api/v1/device/audience", headers=dev(tok), json={"people": 12, "near": 3, "dwell_s": 6.5}).status_code == 200
    assert admin.post("/api/v1/device/audience", headers=dev(tok), json={"people": 4}).status_code == 200
    s = admin.get("/api/v1/audience/summary", params={"player_id": pid}).json()
    assert s["people"] == 16 and s["samples"] == 1 and not s["simulated"]
    assert admin.post("/api/v1/device/audience", headers=dev(tok), json={"people": 1, "face": "x"}).status_code == 200  # extra fields ignored
    sim, stok = pair_player(admin, "Sim")
    r = admin.post("/api/v1/audience/simulate", params={"player_id": sim, "hours": 24}).json()
    assert r["added"] == 96 and r["simulated"]
    assert admin.get("/api/v1/audience/summary", params={"player_id": sim}).json()["simulated"] is True


def test_polls_one_vote_per_browser(admin):
    on(admin, "interactive")
    p = admin.post("/api/v1/polls", json={"question": "Best talk today?", "options": ["Keynote", "Panel"]}).json()
    tok = p["url"].rsplit("/", 1)[1]
    admin.cookies.clear()
    assert "Best talk today?" in admin.get(f"/p/{tok}").text
    admin.post(f"/p/{tok}", data={"option": 0})
    admin.post(f"/p/{tok}", data={"option": 1})  # same browser changes its vote
    res = admin.get(f"/p/{tok}/results.json").json()
    assert res["total"] == 1 and res["results"][1]["votes"] == 1
    admin.cookies.clear()
    admin.post(f"/p/{tok}", data={"option": 0})
    assert admin.get(f"/p/{tok}/results.json").json()["total"] == 2


def test_requests_inbox_and_moderated_photo_wall(admin):
    on(admin, "staff")
    site = admin.get("/api/v1/sites").json()[0]
    make_user(admin, "staffer", "viewer")
    link = admin.post(f"/api/v1/sites/{site['id']}/photo-wall-link").json()["url"]
    tok = link.rsplit("/", 1)[1]
    login_as(admin, "staffer", "Passw0rdLong")
    r = admin.post("/api/v1/requests", json={"title": "Lunch menu has the wrong soup", "body": "Pumpkin, not leek"})
    assert r.status_code == 201
    assert admin.put(f"/api/v1/requests/{r.json()['id']}", json={"status": "approved"}).status_code == 403
    admin.cookies.clear()
    up = admin.post(f"/share/{tok}", files={"file": ("me.png", png_bytes(), "image/png")}, data={"name": "Sam"})
    assert up.status_code == 200
    assert admin.post(f"/share/{tok}", files={"file": ("x.gif", b"GIF89a", "image/gif")}).status_code == 415
    login_as(admin, "admin", "Sup3rSecretPass")
    inbox = admin.get("/api/v1/requests").json()
    sub = next(x for x in inbox if x["kind"] == "submission")
    assert sub["submitted_by"] == "public: Sam"
    assert admin.get(f"/api/v1/media/{sub['media_id']}").json()["approval_status"] == "pending"
    admin.put(f"/api/v1/requests/{sub['id']}", json={"status": "approved"})
    assert admin.get(f"/api/v1/media/{sub['media_id']}").json()["approval_status"] == "approved"


def test_building_event_turns_a_switch_condition(admin):
    on(admin, "venue_systems")
    c = admin.post("/api/v1/conditions", json={"name": "Lift out", "kind": "switch"})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    admin.put("/api/v1/venue-systems/building-map", json={"lift_out_of_service": {"condition_id": cid, "state": True},
                                                           "lift_restored": {"condition_id": cid, "state": False}})
    r = admin.post("/api/v1/venue-systems/building-event", json={"event": "lift_out_of_service", "where": "Lift 2"}).json()
    assert r["condition"] == {"condition_id": cid, "state": True}
    r = admin.post("/api/v1/venue-systems/building-event", json={"event": "lift_restored"}).json()
    assert r["condition"]["state"] is False
    cue = admin.post("/api/v1/venue-systems/cue", json={"channels": {"1": 255, "2": 128}}).json()
    assert cue["simulated"] and cue["channels_set"] == 2


def test_artnet_packet_format():
    pkt = drivers.artnet_packet(3, [255, 0, 128], sequence=7)
    assert pkt[:8] == b"Art-Net\x00"
    assert struct.unpack("<H", pkt[8:10])[0] == 0x5000 and struct.unpack(">H", pkt[10:12])[0] == 14
    assert pkt[12] == 7 and struct.unpack("<H", pkt[14:16])[0] == 3
    assert struct.unpack(">H", pkt[16:18])[0] == 4  # padded to an even length
    assert pkt[18:22] == bytes([255, 0, 128, 0])
    sent = []
    d = drivers.ArtNetDmx(host="10.0.0.50", sender=lambda b, t: sent.append((b, t)))
    d.send(drivers.Cue("warm", 0, {1: 200}))
    assert sent[0][1] == ("10.0.0.50", 6454) and sent[0][0][18] == 200


def test_content_checks():
    doc = {"background": {"color": "#ffffff"}, "elements": [
        {"id": "t1", "type": "text", "x": 200, "y": 200, "w": 800, "h": 100, "style": {"color": "#bbbbbb", "fontSize": 40}},
        {"id": "t2", "type": "text", "x": 5, "y": 1000, "w": 600, "h": 60, "style": {"color": "#000000", "fontSize": 18}},
        {"id": "box", "type": "shape", "x": 1000, "y": 100, "w": 800, "h": 400, "style": {"background": "#102030"}},
        {"id": "t3", "type": "text", "x": 1100, "y": 200, "w": 600, "h": 100, "style": {"color": "#ffffff", "fontSize": 60}},
        {"id": "f", "type": "image", "x": 0, "y": 0, "w": 10, "h": 10, "animation": {"in": "flash", "duration_ms": 150}},
    ]}
    found = checks.check_layout(doc, 1920, 1080)
    kinds = {(f["element"], f["check"]) for f in found}
    assert ("t1", "contrast") in kinds and ("t2", "text_size") in kinds and ("t2", "safe_area") in kinds
    assert ("f", "flashing") in kinds
    assert not any(e == "t3" for e, _ in kinds)  # white on the dark box is fine
    assert checks.contrast("#000000", "#ffffff") == 21.0


def test_retention_deletes_old_anonymous_data(admin):
    from signmaster.db import SessionLocal
    from signmaster.models import AudienceSample
    pid, _ = pair_player(admin, "Old")
    old = datetime.now(timezone.utc) - timedelta(days=200)
    with SessionLocal() as db:
        db.add(AudienceSample(player_id=pid, bucket=old, people=3))
        db.add(AudienceSample(player_id=pid, bucket=datetime.now(timezone.utc), people=3))
        db.commit()
        done = roadmap.hourly(db)
        assert done["deleted"] == 1
        assert db.query(AudienceSample).count() == 1


def test_each_screen_shows_its_language(admin):
    lay = admin.post("/api/v1/layouts", json={"name": "Welcome", "document": {"elements": [
        {"id": "t", "type": "text", "x": 0, "y": 0, "w": 400, "h": 100, "props": {"text": "Welcome", "i18n": {"fr": "Bienvenue", "zh": "欢迎"}}}]}}).json()
    pl = admin.post("/api/v1/playlists", json={"name": "Hello", "items": [{"item_type": "layout", "layout_id": lay["id"]}]}).json()
    fr, ftok = pair_player(admin, "Paris door")
    en, etok = pair_player(admin, "Sydney door")
    for p in (fr, en):
        schedule(admin, pl["id"], p)
    admin.patch(f"/api/v1/players/{fr}", json={"options": {"language": "fr"}})
    text = lambda tok: manifest(admin, tok)["layouts"][str(lay["id"])]["document"]["elements"][0]["props"]["text"]
    assert text(ftok) == "Welcome"  # feature off: as written
    on(admin, "languages")
    assert text(ftok) == "Bienvenue" and text(etok) == "Welcome"
