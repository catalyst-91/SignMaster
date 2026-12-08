"""Generates the built-in SIGNMASTER Studio template library (server/signmaster/templates_lib).

Document format: see docs/STUDIO_FORMAT.md. Coordinates are layout pixels.
Run: python tools/gen_templates.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from template_blueprints import BLUEPRINTS, THEMES, Canvas  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "server" / "signmaster" / "templates_lib"
FONT = "Inter, 'Segoe UI', Roboto, Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"
_n = 0


def el(type_, x, y, w, h, props=None, style=None, name=None, anim=None, timeline=None, **kw):
    global _n
    _n += 1
    d = {"id": f"e{_n}", "type": type_, "name": name or type_.title(), "x": x, "y": y, "w": w, "h": h,
         "rotation": 0, "opacity": 1, "locked": False, "hidden": False,
         "style": style or {}, "props": props or {},
         "animation": anim or {"in": "fade", "out": "none", "duration_ms": 600, "delay_ms": 0},
         "timeline": timeline or {"start_ms": 0, "end_ms": None}}
    d.update(kw)
    return d


def text(x, y, w, h, t, size=48, color="#ffffff", weight=600, align="left", family=FONT, **style):
    return el("text", x, y, w, h, {"text": t}, {"color": color, "fontSize": size, "fontWeight": weight,
                                               "fontFamily": family, "align": align, "valign": "middle",
                                               "lineHeight": 1.15, **style}, name=t[:24])


def rect(x, y, w, h, fill, radius=0, **style):
    return el("shape", x, y, w, h, {"shape": "rect"}, {"fill": fill, "radius": radius, **style}, name="Panel")


PURPOSE_BY_CATEGORY = {"Welcome": "welcome", "Menus": "menu", "Advertising": "promo", "Events": "event",
                       "Announcements": "info", "Weather": "info", "Information": "info", "Wayfinding": "wayfinding"}
NEEDS = {"weather": "weather", "rss": "rss", "ticker": None, "datatable": "json", "datavalue": "json",
         "calendar": "ical", "social": "instagram"}


def _needs(elements):
    out = []
    for e in elements:
        k = NEEDS.get(e["type"])
        if k and k not in out and "datasource_id" in e.get("props", {}):
            out.append(k)
    return out


def save(key, name, category, desc, w, h, bg, elements, duration=15000, purpose=None, theme=None, mood=None,
         tags=None, needs=None):
    global _n
    doc = {"version": 1, "background": bg, "elements": elements}
    (OUT / f"{key}.json").write_text(json.dumps({
        "name": name, "category": category, "description": desc, "width": w, "height": h, "duration_ms": duration,
        "purpose": purpose or PURPOSE_BY_CATEGORY.get(category, "info"),
        "orientation": "portrait" if h > w else "landscape",
        "theme": theme, "mood": mood, "tags": tags or [], "needs": needs if needs is not None else _needs(elements),
        "document": doc}, separators=(",", ":")))
    _n = 0


def write_blueprints():
    count = 0
    for bp in BLUEPRINTS:
        for tk in bp.themes:
            t = THEMES[tk]
            for orient in bp.orientations:
                w, h = (1920, 1080) if orient == "landscape" else (1080, 1920)
                c = Canvas(w, h, t)
                bp.build(c)
                bg = {"color": t.bg}
                if t.gradient:
                    bg["gradient"] = t.gradient
                suffix = "" if len(bp.themes) == 1 else f", {t.label}"
                save(f"{bp.key}-{tk}-{orient}", f"{bp.name}{suffix}", bp.category, bp.description, w, h, bg, c.els,
                     bp.duration, bp.purpose, tk, t.mood, bp.tags, bp.needs)
                count += 1
    return count


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for p in OUT.glob("*.json"):
        p.unlink()

    # 1 Welcome screen
    save("welcome-corporate", "Corporate Welcome", "Welcome", "Visitor welcome with clock and date", 1920, 1080,
         {"color": "#0b1020", "gradient": "linear-gradient(135deg,#0b1020 0%,#1b2a55 60%,#2d4cc8 100%)"}, [
             rect(0, 980, 1920, 100, "rgba(0,0,0,0.35)"),
             text(140, 300, 1300, 120, "Welcome", 120, weight=800),
             text(140, 430, 1400, 90, "We're delighted to have you with us today", 52, color="#c9d4ff", weight=400),
             rect(140, 560, 220, 8, "#5b8cff", radius=4),
             el("clock", 1400, 60, 420, 120, {"format": "24h", "seconds": False}, {"color": "#fff", "fontSize": 96, "fontWeight": 700, "fontFamily": FONT, "align": "right"}),
             el("date", 1200, 180, 620, 60, {"style": "long"}, {"color": "#c9d4ff", "fontSize": 36, "fontFamily": FONT, "align": "right"}),
             text(140, 995, 1640, 70, "Please sign in at reception  •  Wi-Fi: Guest", 34, color="#e3e8ff", weight=500),
         ])

    # 2 Restaurant menu (landscape)
    items = [("Classic Burger", "$18"), ("Grilled Barramundi", "$26"), ("Caesar Salad", "$16"), ("Margherita Pizza", "$21"),
             ("Steak Sandwich", "$22"), ("Pumpkin Risotto", "$20")]
    els = [rect(0, 0, 1920, 170, "#111"), text(80, 30, 1000, 110, "Today's Menu", 92, color="#f5c26b", family=SERIF, weight=700),
           el("image", 1180, 200, 680, 820, {"media_id": None, "fit": "cover"}, {"radius": 24}, name="Hero image")]
    for i, (n, pr) in enumerate(items):
        y = 220 + i * 130
        els += [text(90, y, 820, 70, n, 50, weight=600), text(900, y, 200, 70, pr, 50, color="#f5c26b", align="right", weight=700),
                text(90, y + 62, 1000, 46, "Fresh, local ingredients • GF option", 28, color="#b8b1a6", weight=400)]
    save("menu-restaurant", "Restaurant Menu Board", "Menus", "Six-item menu with prices and hero image", 1920, 1080,
         {"color": "#1a1410", "gradient": "linear-gradient(180deg,#1f1813,#120e0b)"}, els)

    # 3 Portrait cafe menu
    els = [text(60, 80, 960, 140, "CAFÉ", 140, color="#3b2a20", align="center", weight=900, letterSpacing=12),
           text(60, 230, 960, 60, "Coffee • Tea • Pastries", 40, color="#7a5c46", align="center", weight=500)]
    for i, (n, pr) in enumerate([("Flat White", "$5.00"), ("Cappuccino", "$5.00"), ("Long Black", "$4.50"), ("Chai Latte", "$5.50"),
                                  ("Hot Chocolate", "$5.50"), ("Croissant", "$6.00"), ("Banana Bread", "$6.50")]):
        y = 380 + i * 150
        els += [rect(80, y, 920, 120, "rgba(255,255,255,0.65)", radius=20),
                text(120, y + 20, 600, 80, n, 52, color="#3b2a20"), text(700, y + 20, 260, 80, pr, 52, color="#a0522d", align="right", weight=800)]
    els.append(el("qr", 400, 1520, 280, 280, {"data": "https://example.com/menu"}, {}, name="Order QR"))
    els.append(text(60, 1810, 960, 60, "Scan to order ahead", 36, color="#3b2a20", align="center", weight=500))
    save("menu-cafe-portrait", "Café Menu (Portrait)", "Menus", "Portrait drinks menu with order QR code", 1080, 1920,
         {"color": "#f3e6d6", "gradient": "linear-gradient(180deg,#f6ebde,#e8d3bb)"}, els)

    # 4 Advertising promo
    save("promo-sale", "Promotional Sale", "Advertising", "Bold sale banner with countdown", 1920, 1080,
         {"color": "#e0245e", "gradient": "linear-gradient(120deg,#ff4d6d 0%,#c9184a 55%,#590d22 100%)"}, [
             el("image", 1000, 0, 920, 1080, {"media_id": None, "fit": "cover"}, {}, name="Product image"),
             rect(1000, 0, 920, 1080, "linear-gradient(90deg,rgba(201,24,74,1),rgba(201,24,74,0))"),
             text(110, 180, 900, 120, "MID-SEASON", 90, weight=900, letterSpacing=6),
             text(100, 310, 1100, 280, "50% OFF", 210, weight=900, lineHeight=1, textShadow="0 8px 30px rgba(0,0,0,0.35)",
                  anim={"in": "zoom", "out": "none", "duration_ms": 800, "delay_ms": 200}),
             text(110, 620, 860, 70, "Selected styles • In store & online", 44, color="#ffe5ec", weight=500),
             el("countdown", 110, 760, 820, 130, {"target": "2027-01-31T23:59:00", "label": "Ends in", "done_text": "Sale ended"},
                {"color": "#fff", "fontSize": 64, "fontWeight": 800, "fontFamily": FONT}),
         ])

    # 5 Event schedule
    sess = [("09:00", "Registration & Coffee", "Foyer"), ("09:30", "Opening Keynote", "Main Hall"), ("10:45", "Breakout Sessions", "Rooms 1-4"),
            ("12:30", "Lunch", "Terrace"), ("13:30", "Panel Discussion", "Main Hall"), ("15:00", "Networking", "Foyer")]
    els = [text(100, 60, 1400, 110, "Event Schedule", 88, weight=800), el("date", 1300, 80, 520, 70, {"style": "long"},
           {"color": "#9fb3c8", "fontSize": 36, "fontFamily": FONT, "align": "right"}), rect(100, 185, 1720, 4, "#38bdf8")]
    for i, (t, n, r) in enumerate(sess):
        y = 230 + i * 135
        els += [rect(100, y, 1720, 115, "rgba(255,255,255,0.06)", radius=16), text(140, y + 18, 220, 80, t, 54, color="#38bdf8", weight=800),
                text(400, y + 18, 1000, 80, n, 50), text(1400, y + 18, 380, 80, r, 40, color="#9fb3c8", align="right", weight=500)]
    save("event-schedule", "Event Schedule", "Events", "Conference agenda with rooms", 1920, 1080,
         {"color": "#0f172a", "gradient": "linear-gradient(160deg,#0f172a,#1e293b)"}, els)

    # 6 Announcement
    save("announcement", "Announcement", "Announcements", "Large headline announcement with icon panel", 1920, 1080,
         {"color": "#0d1b2a", "gradient": "radial-gradient(circle at 20% 20%,#1b263b,#0d1b2a)"}, [
             rect(120, 160, 14, 760, "#ffb703", radius=7),
             text(190, 160, 1500, 90, "ANNOUNCEMENT", 48, color="#ffb703", weight=800, letterSpacing=8),
             text(190, 270, 1550, 330, "Building maintenance this Saturday from 8am to 2pm", 96, weight=800),
             text(190, 650, 1500, 180, "Lifts on the east side will be unavailable. Please use the west lifts or stairs. Thank you for your patience.", 44, color="#cbd5e1", weight=400),
             el("clock", 1500, 940, 320, 90, {"format": "24h"}, {"color": "#94a3b8", "fontSize": 54, "fontFamily": FONT, "align": "right"}),
         ])

    # 7 Weather board
    save("weather-board", "Weather Board", "Weather", "Current conditions and 7-day forecast (connect a weather data source)", 1920, 1080,
         {"color": "#0369a1", "gradient": "linear-gradient(180deg,#0ea5e9 0%,#0369a1 70%,#075985 100%)"}, [
             text(100, 60, 1200, 100, "Local Weather", 80, weight=800),
             el("clock", 1400, 60, 420, 100, {"format": "24h"}, {"color": "#fff", "fontSize": 80, "fontWeight": 700, "fontFamily": FONT, "align": "right"}),
             el("weather", 100, 200, 1720, 760, {"datasource_id": None, "mode": "full"}, {"color": "#fff", "fontFamily": FONT, "fontSize": 40}, name="Weather"),
             text(100, 990, 1720, 50, "Weather data by Open-Meteo.com", 30, color="#e0f2fe", weight=400, align="right"),
         ])

    # 8 Corporate info display with news ticker
    save("info-corporate", "Corporate Information", "Information", "KPIs, messages, clock and RSS news ticker", 1920, 1080,
         {"color": "#111827"}, [
             rect(0, 0, 1920, 120, "#1f2937"), text(60, 15, 900, 90, "Company Update", 56, weight=800),
             el("clock", 1500, 15, 360, 90, {"format": "24h"}, {"color": "#fff", "fontSize": 60, "fontWeight": 700, "fontFamily": FONT, "align": "right"}),
             el("playlist", 60, 160, 1160, 780, {"playlist_id": None}, {"radius": 18}, name="Content zone"),
             rect(1260, 160, 600, 370, "#1e3a8a", radius=18), text(1300, 190, 520, 60, "Safety", 40, color="#93c5fd"),
             text(1300, 260, 520, 220, "142 days without a lost-time injury", 52, weight=800),
             rect(1260, 570, 600, 370, "#14532d", radius=18), text(1300, 600, 520, 60, "This Month", 40, color="#86efac"),
             el("datavalue", 1300, 670, 520, 140, {"datasource_id": None, "path": "value", "prefix": "", "suffix": "%"},
                {"color": "#fff", "fontSize": 110, "fontWeight": 900, "fontFamily": FONT}, name="KPI value"),
             text(1300, 820, 520, 80, "Customer satisfaction", 36, color="#bbf7d0", weight=500),
             el("ticker", 0, 980, 1920, 100, {"datasource_id": None, "speed": 120, "separator": "   •   ", "fallback": "Welcome to SIGNMASTER"},
                {"color": "#fff", "fill": "#b91c1c", "fontSize": 44, "fontWeight": 600, "fontFamily": FONT}, name="News ticker"),
         ])

    # 9 Parking availability
    levels = [("Level 1", "free_l1"), ("Level 2", "free_l2"), ("Level 3", "free_l3"), ("Roof", "free_roof")]
    els = [text(80, 50, 1300, 120, "Car Park Availability", 88, weight=900),
           el("clock", 1500, 60, 340, 100, {"format": "24h"}, {"color": "#fff", "fontSize": 72, "fontWeight": 700, "fontFamily": FONT, "align": "right"})]
    for i, (lab, key) in enumerate(levels):
        x = 80 + i * 450
        els += [rect(x, 230, 410, 620, "#18181b", radius=28, stroke="#22c55e", strokeWidth=6), text(x, 270, 410, 80, lab, 52, align="center"),
                el("datavalue", x, 380, 410, 300, {"datasource_id": None, "path": key, "fallback": "--"},
                   {"color": "#22c55e", "fontSize": 220, "fontWeight": 900, "fontFamily": FONT, "align": "center"}, name=f"{lab} spaces"),
                text(x, 700, 410, 70, "spaces free", 40, color="#a1a1aa", align="center", weight=500)]
    els.append(text(80, 920, 1760, 90, "Ticketless parking — your plate is your ticket. Pay at exit or online.", 44, color="#e4e4e7", weight=500, align="center"))
    save("parking-availability", "Ticketless Parking Availability", "Information",
         "Live per-level space counts from a push or JSON data source", 1920, 1080, {"color": "#09090b"}, els, duration=30000)

    # 10 Task board
    save("task-board", "Team Task Board", "Information", "Task list from Google Sheets / JSON / push data source", 1920, 1080,
         {"color": "#0b132b", "gradient": "linear-gradient(135deg,#0b132b,#1c2541)"}, [
             text(80, 50, 1200, 110, "Today's Tasks", 84, weight=800),
             el("date", 1300, 70, 540, 70, {"style": "long"}, {"color": "#9aa5ce", "fontSize": 36, "fontFamily": FONT, "align": "right"}),
             el("datatable", 80, 200, 1760, 800, {"datasource_id": None, "columns": ["Task", "Owner", "Due", "Status"], "max_rows": 10},
                {"color": "#fff", "fontSize": 38, "fontFamily": FONT, "headerFill": "#3a506b", "rowFill": "rgba(255,255,255,0.05)"}, name="Task table"),
         ], duration=30000)

    # 11 News screen
    save("news-headlines", "News Headlines", "Information", "Rotating RSS headlines with ticker", 1920, 1080,
         {"color": "#0a0a0a"}, [
             rect(0, 0, 1920, 140, "#b91c1c"), text(70, 20, 800, 100, "LATEST NEWS", 72, weight=900, letterSpacing=4),
             el("clock", 1500, 25, 360, 90, {"format": "24h"}, {"color": "#fff", "fontSize": 64, "fontWeight": 700, "fontFamily": FONT, "align": "right"}),
             el("rss", 70, 200, 1780, 700, {"datasource_id": None, "rotate_s": 10, "show_summary": True, "show_image": True},
                {"color": "#fff", "fontSize": 72, "fontWeight": 800, "fontFamily": FONT}, name="Headlines"),
             el("ticker", 0, 980, 1920, 100, {"datasource_id": None, "speed": 110, "separator": "  ◆  ", "fallback": "News unavailable"},
                {"color": "#fff", "fill": "#1f1f1f", "fontSize": 42, "fontWeight": 600, "fontFamily": FONT}, name="Ticker"),
         ])

    # 12 Wayfinding directory (portrait)
    dirs = [("Reception", "Ground", "→"), ("Meeting Rooms 1–6", "Level 1", "↑"), ("Cafeteria", "Level 2", "↑"), ("Training Centre", "Level 3", "↑"),
            ("Accessible Toilets", "Ground", "←"), ("Car Park", "Basement", "↓")]
    els = [rect(0, 0, 1080, 260, "#0f766e"), text(60, 60, 960, 140, "Directory", 110, weight=900)]
    for i, (n, lvl, arrow) in enumerate(dirs):
        y = 320 + i * 230
        els += [rect(50, y, 980, 200, "#f8fafc", radius=24), text(90, y + 30, 640, 80, n, 52, color="#0f172a", weight=800),
                text(90, y + 110, 640, 60, lvl, 38, color="#475569", weight=500), text(820, y + 30, 170, 140, arrow, 120, color="#0f766e", align="center", weight=900)]
    els.append(el("qr", 780, 1690, 200, 200, {"data": "https://example.com/map"}, {}, name="Map QR"))
    els.append(text(60, 1720, 700, 140, "Scan for an interactive map", 44, color="#0f172a", weight=600))
    save("wayfinding-directory", "Wayfinding Directory (Portrait)", "Wayfinding", "Building directory with arrows", 1080, 1920,
         {"color": "#e2e8f0"}, els)

    # 13 Video wall / full-bleed video with lower third
    save("fullscreen-video", "Full-screen Video + Lower Third", "Advertising", "Video background with branded lower third", 1920, 1080,
         {"color": "#000"}, [
             el("video", 0, 0, 1920, 1080, {"media_id": None, "fit": "cover", "muted": True, "loop": True}, {}, name="Background video"),
             rect(0, 820, 1920, 260, "linear-gradient(0deg,rgba(0,0,0,0.85),rgba(0,0,0,0))"),
             text(100, 880, 1400, 100, "Your headline here", 80, weight=800, anim={"in": "slide-up", "out": "none", "duration_ms": 700, "delay_ms": 500}),
             text(100, 980, 1400, 60, "Supporting message and call to action", 40, color="#d4d4d8", weight=500,
                  anim={"in": "slide-up", "out": "none", "duration_ms": 700, "delay_ms": 800}),
         ])
    n = write_blueprints()
    print(f"{n} blueprint templates plus 13 classics written to", OUT)


if __name__ == "__main__":
    main()
