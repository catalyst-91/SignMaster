import json
from datetime import date, datetime
from pathlib import Path

import pytest

from signmaster.schedule_engine import Rule, find_conflicts, occurrences, resolve

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "protocol" / "test-vectors" / "schedule.json").read_text())


@pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["name"] for c in VECTORS["cases"]])
def test_shared_vectors(case):
    rules = [Rule.from_dict(s) for s in case["schedules"]]
    hol = {date.fromisoformat(h) for h in case.get("holidays", [])}
    manual = case.get("manual") or {}
    for chk in case["checks"]:
        res = resolve(rules, datetime.fromisoformat(chk["at"]), hol, manual_state=manual.get("state"),
                      manual_until=datetime.fromisoformat(manual["until"]) if manual.get("until") else None,
                      fallback_playlist_id=case.get("fallback_playlist_id"), conditions=chk.get("conditions"),
                      takeover=chk.get("takeover"))
        assert res.as_dict() == chk["expect"], chk["at"]


def test_occurrences_overnight_spill():
    r = Rule.from_dict({"id": 1, "content_type": "blackout", "start_date": "2026-12-01", "start_time": "22:00",
                        "end_time": "06:00", "days": "0"})
    occ = occurrences(r, date(2026, 12, 8), date(2026, 12, 8), set())  # Tuesday: spill from Monday
    assert occ == [(datetime(2026, 12, 7, 22), datetime(2026, 12, 8, 6))]


def test_conflict_detection_only_for_equal_priority():
    a = Rule.from_dict({"id": 1, "content_type": "playlist", "content_id": 1, "start_date": "2026-12-01",
                        "start_time": "09:00", "end_time": "12:00"})
    b = Rule.from_dict({"id": 2, "content_type": "playlist", "content_id": 2, "start_date": "2026-12-01",
                        "start_time": "11:00", "end_time": "13:00"})
    c = Rule.from_dict({"id": 3, "content_type": "playlist", "content_id": 3, "start_date": "2026-12-01",
                        "priority": 50})
    conf = find_conflicts([a, b, c], date(2026, 12, 7), date(2026, 12, 7), set())
    assert len(conf) == 1 and {conf[0]["a"], conf[0]["b"]} == {1, 2}
    assert conf[0]["from"] == "2026-12-07T11:00:00"
