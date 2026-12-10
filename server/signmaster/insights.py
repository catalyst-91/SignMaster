"""Analytics helpers (pure): unusual-change detection, cost and return per screen, what-if on share
of voice, and the "learn from results" optimiser that shifts airtime toward better-performing items
within limits the venue sets.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from statistics import mean, pstdev
from typing import Any


# ------------------------------------------------------------------ anomalies

def anomalies(series: list[float], window: int = 14, threshold: float = 3.0, min_sd: float = 1.0) -> list[dict[str, Any]]:
    """Points that sit more than `threshold` standard deviations from the trailing window's mean.
    Used for plays per day, scans per day, audience per hour. A flat history uses min_sd so a single
    small blip isn't flagged."""
    out = []
    for i in range(window, len(series)):
        hist = series[i - window:i]
        m, sd = mean(hist), max(pstdev(hist), min_sd)
        z = (series[i] - m) / sd
        if abs(z) >= threshold:
            out.append({"index": i, "value": series[i], "expected": round(m, 2), "z": round(z, 2),
                        "direction": "up" if z > 0 else "down"})
    return out


# ------------------------------------------------------------------ ROI

def roi(screens: int, hardware_cost: float, monthly_running: float, months: int, revenue_per_month: float,
        content_cost_per_month: float = 0.0) -> dict[str, float | None]:
    """Total cost of ownership over `months`, return, and months until it pays for itself."""
    cost = screens * hardware_cost + months * (screens * monthly_running + content_cost_per_month)
    revenue = months * revenue_per_month
    monthly_net = revenue_per_month - screens * monthly_running - content_cost_per_month
    payback = None
    if monthly_net > 0:
        payback = round(screens * hardware_cost / monthly_net, 1)
    return {"total_cost": round(cost, 2), "total_revenue": round(revenue, 2), "net": round(revenue - cost, 2),
            "roi_pct": round((revenue - cost) * 100 / cost, 1) if cost else None,
            "cost_per_screen_month": round(cost / (screens * months), 2) if screens and months else None,
            "payback_months": payback}


# ------------------------------------------------------------------ what-if

def what_if_share(current: dict[str, float], change: dict[str, float]) -> dict[str, Any]:
    """New shares if some advertisers' shares change, the unsold remainder absorbing the difference."""
    new = {**current, **change}
    sold = sum(new.values())
    return {"shares": new, "sold": round(sold, 1), "unsold": round(100 - sold, 1), "overbooked": sold > 100}


# ------------------------------------------------------------------ optimiser

@dataclass
class Arm:
    key: str
    plays: int
    wins: int          # plays followed by a scan, sale or dwell event
    floor: float = 5   # minimum % of airtime (venue's limit)
    cap: float = 60    # maximum % of airtime


def optimise(arms: list[Arm], samples: int = 2000, seed: int | None = None) -> dict[str, Any]:
    """Thompson sampling: estimate each item's chance of being the best performer from Beta posteriors,
    use that as its airtime weight, then clamp to each item's floor and cap and renormalise. Items with
    few plays keep a fair share while there's little evidence (exploration)."""
    if not arms:
        return {"weights": {}, "best": None}
    rng = random.Random(seed)
    best_counts = {a.key: 0 for a in arms}
    for _ in range(samples):
        draws = {a.key: rng.betavariate(1 + a.wins, 1 + max(0, a.plays - a.wins)) for a in arms}
        best_counts[max(draws, key=draws.get)] += 1
    raw = {k: v * 100 / samples for k, v in best_counts.items()}
    weights = _clamp(raw, {a.key: (a.floor, a.cap) for a in arms})
    rates = {a.key: round(a.wins / a.plays, 4) if a.plays else None for a in arms}
    return {"weights": weights, "best": max(raw, key=raw.get), "rates": rates}


def _clamp(w: dict[str, float], limits: dict[str, tuple[float, float]]) -> dict[str, float]:
    """Fit weights into [floor, cap] per item while summing to 100 (iterative water-filling).
    If the caps and floors leave airtime over, it goes evenly to the items still below their cap."""
    keys = list(w)
    fixed: dict[str, float] = {}
    out: dict[str, float] = {}
    for _ in range(len(keys) + 1):
        free = [k for k in keys if k not in fixed]
        budget = 100 - sum(fixed.values())
        tot = sum(w[k] for k in free)
        prop = {k: (budget * w[k] / tot if tot else budget / len(free)) for k in free}
        changed = False
        for k in free:
            lo, hi = limits[k]
            if prop[k] < lo:
                fixed[k] = lo
                changed = True
            elif prop[k] > hi:
                fixed[k] = hi
                changed = True
        out = {**fixed, **prop}
        if not changed or not free:
            break
    left = 100 - sum(out.values())
    for _ in range(len(keys)):
        room = [k for k in keys if out[k] < limits[k][1] - 1e-9]
        if left <= 1e-9 or not room:
            break
        each = left / len(room)
        for k in room:
            add = min(each, limits[k][1] - out[k])
            out[k] += add
            left -= add
    return {k: round(out[k], 1) for k in keys}
