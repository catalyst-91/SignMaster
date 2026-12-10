"""Scheduling rules: separation, share of voice, dependencies, reservations, place-and-time rules,
and the plain-language schedule parser."""
from datetime import date, datetime

from signmaster import rules
from signmaster.rules import Reservation, Slot


def keys(order):
    return [s.key for s in order]


def adjacent_conflicts(order, gap=1):
    n = len(order)
    return [(order[i].key, order[(i + j) % n].key) for i in range(n) for j in range(1, gap + 1)
            if n > 1 and rules.conflicts(order[i], order[(i + j) % n])]


def test_competitors_are_kept_apart_including_across_the_loop_restart():
    slots = [Slot("m:1", advertiser="Coke", category="soft drinks"), Slot("m:2", advertiser="Pepsi", category="soft drinks"),
             Slot("m:3", advertiser="Toyota", category="cars"), Slot("m:4", advertiser="Ford", category="cars"),
             Slot("m:5"), Slot("m:6", advertiser="Bank", category="finance")]
    order, warnings = rules.separate(slots)
    assert sorted(keys(order)) == sorted(keys(slots))
    assert adjacent_conflicts(order) == [] and warnings == []


def test_separation_reports_what_cannot_be_met():
    slots = [Slot("m:1", category="cola"), Slot("m:2", category="cola"), Slot("m:3")]
    order, warnings = rules.separate(slots)
    assert warnings  # three items, two competitors: they must meet somewhere in a loop


def test_two_part_ads_stay_together():
    slots = [Slot("m:1", advertiser="Acme", category="x"), Slot("m:9"), Slot("m:2", advertiser="Acme", category="x", after="m:1"), Slot("m:3")]
    order, _ = rules.separate(slots)
    k = keys(order)
    assert k[k.index("m:1") + 1] == "m:2"


def test_share_of_voice_meets_promises_by_airtime():
    slots = [Slot("m:1", 10000, advertiser="Acme", share=50), Slot("m:2", 10000), Slot("m:3", 10000), Slot("m:4", 10000)]
    order, got, warnings = rules.share_of_voice(slots)
    assert abs(got["Acme"]["share"] - 50) <= 5, got
    assert not warnings
    # repeats are spread out, not bunched
    pos = [i for i, s in enumerate(order) if s.key == "m:1"]
    assert all(b - a >= 2 for a, b in zip(pos, pos[1:]))


def test_share_of_voice_with_different_lengths_and_overbooking_warning():
    slots = [Slot("m:1", 15000, advertiser="A", share=30), Slot("m:2", 5000, advertiser="B", share=20), Slot("m:3", 10000)]
    _, got, _ = rules.share_of_voice(slots)
    assert abs(got["A"]["share"] - 30) <= 6 and abs(got["B"]["share"] - 20) <= 6, got
    _, _, warnings = rules.share_of_voice([Slot("m:1", advertiser="A", share=70), Slot("m:2", advertiser="B", share=50)])
    assert "more than the whole loop" in warnings[0]


def test_arrange_combines_both():
    slots = [Slot("m:1", advertiser="Coke", category="cola", share=40), Slot("m:2", advertiser="Pepsi", category="cola"),
             Slot("m:3"), Slot("m:4"), Slot("m:5")]
    order, report = rules.arrange(slots)
    assert report["achieved"]["Coke"]["share"] >= 30
    assert not [c for c in adjacent_conflicts(order) if {"m:1", "m:2"} == set(c)] or report["warnings"]


def test_dependencies():
    s = Slot("m:2", after="m:1", meta={"requires": ["data:3"]})
    assert rules.dependencies_ok(s, {"data:3": True}, {"m:1", "m:2"}) == (True, None)
    ok, why = rules.dependencies_ok(s, {"data:3": False}, {"m:1", "m:2"})
    assert not ok and "data:3" in why
    ok, why = rules.dependencies_ok(Slot("m:2", after="m:1"), {}, {"m:2"})
    assert not ok and "m:1" in why


def test_reservation_capacity():
    a = Reservation(1, "Acme", 60, date(2026, 3, 1), date(2026, 3, 31), ["p1", "p2"])
    b = Reservation(2, "Globex", 30, date(2026, 3, 10), date(2026, 3, 20), ["p2"])
    assert rules.capacity_problems([a], b) == []
    c = Reservation(3, "Initech", 20, date(2026, 3, 15), date(2026, 4, 2), ["p2", "p3"])
    probs = rules.capacity_problems([a, b], c)
    assert len(probs) == 1 and probs[0].startswith("p2") and "90%" in probs[0]
    a.status = "cancelled"
    assert rules.capacity_problems([a, b], c) == []


def test_place_and_time_rules():
    rule = [{"flags": ["alcohol", "gambling"], "site_tags": ["near_school"], "hours": ["07:00", "17:00"], "days": "12345"}]
    weekday_noon = datetime(2026, 12, 9, 12, 0)  # Wednesday
    assert rules.compliance_block(["alcohol"], ["near_school"], weekday_noon, rule)
    assert rules.compliance_block(["alcohol"], ["cbd"], weekday_noon, rule) is None
    assert rules.compliance_block(["alcohol"], ["near_school"], datetime(2026, 12, 9, 18, 0), rule) is None
    assert rules.compliance_block(["alcohol"], ["near_school"], datetime(2026, 12, 12, 12, 0), rule) is None  # Saturday
    assert rules.compliance_block([], ["near_school"], weekday_noon, rule) is None
    overnight = [{"flags": ["gambling"], "hours": ["22:00", "06:00"], "reason": "No gambling ads overnight"}]
    assert rules.compliance_block(["gambling"], [], datetime(2026, 12, 9, 23, 30), overnight) == "No gambling ads overnight"
    assert rules.compliance_block(["gambling"], [], datetime(2026, 12, 9, 6, 30), overnight) is None


CONTENT = {"summer menu": "playlist:4", "breakfast specials": "playlist:7", "sunday roast": "layout:2"}
TARGETS = {"foyer": "group:1", "foyer screens": "group:1", "bar tv": "player:abc", "level 2": "group:3"}
TODAY = date(2026, 12, 10)


def test_parser_full_sentence():
    p = rules.parse_schedule("Show Summer Menu on Foyer screens weekdays 7am to 11am until 31 March", CONTENT, TARGETS, TODAY)
    assert p["ok"], p
    assert (p["content"], p["targets"], p["days"]) == ("playlist:4", ["group:1"], "12345")
    assert (p["start_time"], p["end_time"], p["end_date"]) == ("07:00", "11:00", "2027-03-31")
    assert p["summary"] == "Show summer menu on foyer screens on weekdays from 07:00 to 11:00 until 2027-03-31."


def test_parser_dayparts_days_and_ranges():
    p = rules.parse_schedule("play breakfast specials at the bar tv every day at breakfast", CONTENT, TARGETS, TODAY)
    assert p["content"] == "playlist:7" and p["targets"] == ["player:abc"] and p["days"] == "1234567"
    assert (p["start_time"], p["end_time"]) == ("06:00", "11:00")
    p = rules.parse_schedule("Show Sunday Roast on level 2 saturday and sunday from 11:30 to 2pm starting 12/12", CONTENT, TARGETS, TODAY)
    assert p["content"] == "layout:2" and p["days"] == "67" and p["start_time"] == "11:30" and p["end_time"] == "14:00"
    assert p["start_date"] == "2026-12-12"
    p = rules.parse_schedule("show summer menu on foyer monday to wednesday 9 to 5pm", CONTENT, TARGETS, TODAY)
    assert p["days"] == "123" and (p["start_time"], p["end_time"]) == ("09:00", "17:00")
    p = rules.parse_schedule("urgent: show summer menu on all screens", CONTENT, TARGETS, TODAY)
    assert p["targets"] == ["all"] and p["priority"] == "high"


def test_parser_says_what_it_did_not_understand():
    p = rules.parse_schedule("put the thing somewhere nice", CONTENT, TARGETS, TODAY)
    assert not p["ok"] and "which content to show" in p["unclear"] and "which screens" in p["unclear"]
    p = rules.parse_schedule("show summer menu on foyer from 1 March until 1 February 2026", CONTENT, TARGETS, TODAY)
    assert "the end date is before the start date" in p["unclear"]
