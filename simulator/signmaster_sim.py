#!/usr/bin/env python3
"""SIGNMASTER device simulator.

Simulates N players speaking Player Protocol v1: pairing (manual code or enrolment key),
manifest download with SHA-256 verification, heartbeats, schedule resolution (using the
canonical engine), proof-of-play events and command acknowledgement. Use it for protocol
testing and load testing without physical hardware. Simulated results are NEVER evidence of
hardware compatibility.

Examples:
  python simulator/signmaster_sim.py --server http://localhost:8080 --count 1          # prints pairing code
  python simulator/signmaster_sim.py --server http://localhost:8080 --count 50 --enrollment-key sme_...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from signmaster.schedule_engine import Rule, resolve, to_local  # noqa: E402


class SimPlayer(threading.Thread):
    def __init__(self, server: str, idx: int, state_dir: Path, enrollment_key: str | None, interval: int, verbose: bool):
        super().__init__(daemon=True, name=f"sim-{idx}")
        self.server = server.rstrip("/")
        self.idx = idx
        self.state_file = state_dir / f"sim-{idx}.json"
        self.key = enrollment_key
        self.interval = interval
        self.verbose = verbose
        self.http = httpx.Client(base_url=self.server, timeout=30)
        self.state = json.loads(self.state_file.read_text()) if self.state_file.exists() else {"uid": f"sim-{idx}-{random.getrandbits(48):x}"}
        self.manifest: dict | None = None
        self.cache: dict[str, bytes] = {}
        self.stats = {"heartbeats": 0, "downloads": 0, "bytes": 0, "events": 0, "errors": 0}
        self.current_key = None
        self.play_started: datetime | None = None
        self.stop = threading.Event()

    def log(self, *a):
        if self.verbose:
            print(f"[sim-{self.idx}]", *a, flush=True)

    def save(self):
        self.state_file.write_text(json.dumps(self.state))

    @property
    def auth(self):
        return {"Authorization": f"Device {self.state['token']}"}

    def pair(self):
        r = self.http.post("/api/v1/pairing/request", json={
            "platform": "simulator", "device_uid": self.state["uid"], "serial": self.state["uid"], "model": "SIGNMASTER Simulator",
            "app_version": "sim-0.1", "resolution": "1920x1080", "capabilities": {"video_codecs": ["h264"]},
            "enrollment_key": self.key})
        r.raise_for_status()
        req = r.json()
        if not req["auto_approved"]:
            print(f"[sim-{self.idx}] PAIRING CODE: {req['code'][:4]} {req['code'][4:]}  (expires {req['expires_at']})", flush=True)
        while not self.stop.is_set():
            j = self.http.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": req["poll_secret"]}).json()
            if j["status"] == "approved":
                self.state.update(token=j["device_token"], player_id=j["player_id"])
                self.save()
                self.log("paired as", j.get("name"))
                return
            if j["status"] in ("expired", "rejected"):
                return self.pair()
            time.sleep(req.get("poll_interval", 3))

    def sync(self):
        r = self.http.get("/api/v1/device/manifest", headers=self.auth)
        if r.status_code == 401:
            self.log("credential revoked; re-pairing")
            self.state.pop("token", None)
            self.save()
            return False
        r.raise_for_status()
        man = r.json()
        if self.manifest and man["version"] == self.manifest["version"]:
            return True
        for m in man["media"].values():
            if m["sha256"] in self.cache:
                continue
            data = self.http.get(m["url"], headers=self.auth).content
            if hashlib.sha256(data).hexdigest() != m["sha256"]:
                self.stats["errors"] += 1
                self.heartbeat(failed=(man["version"], f"checksum mismatch {m['name']}"))
                return True
            self.cache[m["sha256"]] = data
            self.stats["downloads"] += 1
            self.stats["bytes"] += len(data)
        self.manifest = man
        self.log("activated", man["version"][:10], f"{len(man['media'])} assets")
        return True

    def current(self):
        man = self.manifest
        if not man:
            return None
        p = man["player"]
        local = to_local(datetime.now(timezone.utc), p["timezone"])
        md = p.get("manual_display")
        until = None
        if md and md.get("until_ms"):
            until = to_local(datetime.fromtimestamp(md["until_ms"] / 1000, timezone.utc), p["timezone"])
        return resolve([Rule.from_dict(s) for s in man["schedules"]], local, {date.fromisoformat(h) for h in man["holidays"]},
                       manual_state=md["state"] if md else None, manual_until=until,
                       fallback_playlist_id=p.get("default_playlist_id"))

    def heartbeat(self, failed=None):
        res = self.current()
        body = {"manifest_version": self.manifest["version"] if self.manifest else None,
                "deployment_status": "failed" if failed else ("active" if self.manifest else None),
                "failed_version": failed[0] if failed else None, "failure_reason": failed[1] if failed else None,
                "display_state": res.state if res else None, "display_power": "unknown",
                "current": res.as_dict() if res else None, "resolution": "1920x1080", "storage_total": 32 * 2**30,
                "storage_free": 30 * 2**30, "cache_bytes": sum(len(v) for v in self.cache.values()), "app_version": "sim-0.1"}
        t0 = time.time()
        r = self.http.post("/api/v1/device/heartbeat", headers=self.auth, json=body)
        if r.status_code == 401:
            self.state.pop("token", None)
            return
        j = r.json()
        self.stats["heartbeats"] += 1
        for c in j.get("commands", []):
            self.log("command", c["command"])
            self.http.post(f"/api/v1/device/commands/{c['id']}/ack", headers=self.auth,
                           json={"status": "acked", "result": {"simulated": True}})
        if j.get("manifest_version") and (not self.manifest or j["manifest_version"] != self.manifest["version"]):
            self.sync()
        self.log("heartbeat", res.as_dict() if res else None, f"rtt={int((time.time()-t0)*1000)}ms")

    def record_play(self):
        res = self.current()
        key = res.as_dict() if res else None
        if key != self.current_key:
            if self.current_key and self.play_started and self.current_key["state"] == "ACTIVE" and self.current_key["content_type"]:
                dur = int((datetime.now(timezone.utc) - self.play_started).total_seconds() * 1000)
                ev = {"uid": f"{self.state['uid']}-{int(time.time()*1000)}", "content_type": self.current_key["content_type"],
                      "playlist_id": self.current_key["content_id"] if self.current_key["content_type"] == "playlist" else None,
                      "layout_id": self.current_key["content_id"] if self.current_key["content_type"] == "layout" else None,
                      "media_id": self.current_key["content_id"] if self.current_key["content_type"] == "media" else None,
                      "schedule_id": self.current_key["schedule_id"], "started_at": self.play_started.isoformat(),
                      "duration_ms": dur, "completed": True, "name": "simulated"}
                self.http.post("/api/v1/device/events", headers=self.auth, json={"events": [ev]})
                self.stats["events"] += 1
            self.current_key, self.play_started = key, datetime.now(timezone.utc)

    def run(self):
        while not self.stop.is_set():
            try:
                if not self.state.get("token"):
                    self.pair()
                    continue
                if not self.sync():
                    continue
                last_hb = 0.0
                while not self.stop.is_set() and self.state.get("token"):
                    if time.time() - last_hb >= self.interval:
                        self.heartbeat()
                        last_hb = time.time()
                    self.record_play()
                    time.sleep(1)
            except httpx.HTTPError as exc:
                self.stats["errors"] += 1
                self.log("network error (continuing offline):", exc)
                time.sleep(5)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default="http://localhost:8080")
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--enrollment-key")
    ap.add_argument("--interval", type=int, default=30, help="heartbeat seconds")
    ap.add_argument("--state-dir", default=".sim-state")
    ap.add_argument("--duration", type=int, default=0, help="stop after N seconds (0 = forever)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    state = Path(a.state_dir)
    state.mkdir(exist_ok=True)
    sims = [SimPlayer(a.server, i, state, a.enrollment_key, a.interval, a.verbose or a.count == 1) for i in range(a.count)]
    for s in sims:
        s.start()
        time.sleep(0.05)
    start = time.time()
    try:
        while not a.duration or time.time() - start < a.duration:
            time.sleep(5)
            agg = {k: sum(s.stats[k] for s in sims) for k in sims[0].stats}
            paired = sum(1 for s in sims if s.state.get("token"))
            print(f"[{int(time.time()-start)}s] paired={paired}/{len(sims)} {agg}", flush=True)
    except KeyboardInterrupt:
        pass
    for s in sims:
        s.stop.set()
    agg = {k: sum(s.stats[k] for s in sims) for k in sims[0].stats}
    print(json.dumps({"players": len(sims), **agg}))


if __name__ == "__main__":
    main()
