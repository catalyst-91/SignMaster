"""Responsive template blueprints for the built-in Studio library.

Each blueprint is a function of a Canvas (width, height, theme) that returns elements, so one
design produces a landscape (1920x1080) and a portrait (1080x1920) template. Themes pair a
palette with typefaces from the bundled font library (server/signmaster/static/fonts).

Used by tools/gen_templates.py. Every template carries metadata the recommender uses:
purpose, orientation, theme, mood, tags and the data sources it needs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


def stack(family: str, fallback: str = "Inter, 'Segoe UI', Roboto, Arial, sans-serif") -> str:
    return f"'{family}', {fallback}"


@dataclass(frozen=True)
class Theme:
    key: str
    label: str
    mood: str            # calm | warm | bold | fresh | premium | playful | alert
    bg: str
    surface: str
    text: str
    muted: str
    accent: str
    accent_text: str     # text colour that reads on the accent
    display: str         # display family
    body: str            # body family
    gradient: str | None = None
    display_weight: int = 800
    uppercase_display: bool = False


THEMES = {t.key: t for t in [
    Theme("midnight", "Midnight", "calm", "#10151c", "#1a212b", "#f4f6f8", "#9aa6b5", "#2ec4a9", "#05211c",
          "Manrope", "Inter", "linear-gradient(160deg,#121a24 0%,#0c1117 100%)"),
    Theme("corporate", "Daylight", "calm", "#f3f5f8", "#ffffff", "#141a24", "#5b6676", "#1f5eff", "#ffffff",
          "Plus Jakarta Sans", "Inter"),
    Theme("espresso", "Espresso", "premium", "#1b1411", "#271d18", "#f4ead9", "#bca88f", "#d9a35b", "#1b1411",
          "Playfair Display", "Lato", "linear-gradient(180deg,#211813 0%,#140f0c 100%)", 700),
    Theme("chalk", "Chalkboard", "warm", "#23292c", "#2c3337", "#f3f1ea", "#b8bcb5", "#f2c14e", "#23292c",
          "Permanent Marker", "Barlow", None, 400),
    Theme("fresh", "Fresh", "fresh", "#f5f6ef", "#ffffff", "#1e2a20", "#5e6b5f", "#3c8d5a", "#ffffff",
          "Outfit", "DM Sans", None, 700),
    Theme("signal", "Signal", "bold", "#0b0b0c", "#18181b", "#ffffff", "#a1a1aa", "#ff4d2e", "#ffffff",
          "Bebas Neue", "Barlow", None, 400, True),
    Theme("neon", "Neon stage", "playful", "#0c0a1f", "#17143a", "#ffffff", "#a9a3d9", "#b45cff", "#ffffff",
          "Space Grotesk", "Sora", "linear-gradient(135deg,#0c0a1f 0%,#1d1450 55%,#3a1170 100%)", 700),
    Theme("safety", "Safety", "alert", "#111111", "#1c1c1c", "#ffffff", "#bdbdbd", "#ffd400", "#111111",
          "Archivo Black", "Archivo", None, 400, True),
    Theme("harbour", "Harbour", "calm", "#0d2b3e", "#123a52", "#f1f7fb", "#9dbbd0", "#4fc3f7", "#06212f",
          "Sora", "Source Sans 3", "linear-gradient(160deg,#0f3550 0%,#0a2232 100%)", 700),
]}


@dataclass
class Canvas:
    w: int
    h: int
    t: Theme
    els: list = field(default_factory=list)
    _n: int = 0

    @property
    def portrait(self) -> bool:
        return self.h > self.w

    @property
    def u(self) -> float:
        """Type unit: 1.0 on a 1080-pixel short side."""
        return min(self.w, self.h) / 1080

    @property
    def m(self) -> int:
        return round(min(self.w, self.h) * 0.06)

    def px(self, v: float) -> int:
        return round(v * self.u)

    # ------------------------------------------------------------ primitives
    def add(self, type_, x, y, w, h, props=None, style=None, name=None, anim=None, **kw):
        self._n += 1
        d = {"id": f"e{self._n}", "type": type_, "name": name or type_.title(), "x": round(x), "y": round(y),
             "w": max(1, round(w)), "h": max(1, round(h)), "rotation": 0, "opacity": 1, "locked": False, "hidden": False,
             "style": style or {}, "props": props or {},
             "animation": anim or {"in": "fade", "out": "none", "duration_ms": 600, "delay_ms": 0},
             "timeline": {"start_ms": 0, "end_ms": None}}
        d.update(kw)
        self.els.append(d)
        return d

    def tstyle(self, size, color=None, weight=None, family=None, align="left", valign="middle", **extra):
        return {"color": color or self.t.text, "fontSize": self.px(size), "fontWeight": weight or 500,
                "fontFamily": family or stack(self.t.body), "align": align, "valign": valign, "lineHeight": 1.18, **extra}

    def display(self, x, y, w, h, text, size, color=None, align="left", name=None, anim=None, **extra):
        st = self.tstyle(size, color, self.t.display_weight, stack(self.t.display), align, **extra)
        st["lineHeight"] = 1.05
        if self.t.uppercase_display:
            st["uppercase"] = True
            st.setdefault("letterSpacing", 2)
        return self.add("text", x, y, w, h, {"text": text}, st, name or text[:24], anim)

    def text(self, x, y, w, h, text, size, color=None, weight=500, align="left", valign="middle", name=None, **extra):
        return self.add("text", x, y, w, h, {"text": text}, self.tstyle(size, color, weight, None, align, valign, **extra),
                        name or text[:24])

    def rect(self, x, y, w, h, fill=None, radius=0, name="Panel", **style):
        return self.add("shape", x, y, w, h, {"shape": "rect"}, {"fill": fill or self.t.surface, "radius": self.px(radius), **style}, name)

    def image(self, x, y, w, h, name="Image", radius=0):
        return self.add("image", x, y, w, h, {"media_id": None, "fit": "cover"}, {"radius": self.px(radius)}, name)

    def clock(self, x, y, w, h, size=72, align="right", color=None):
        return self.add("clock", x, y, w, h, {"format": "24h", "seconds": False},
                        self.tstyle(size, color, 700, stack(self.t.display), align), "Clock")

    def date(self, x, y, w, h, size=34, align="right", color=None):
        return self.add("date", x, y, w, h, {"style": "long"}, self.tstyle(size, color or self.t.muted, 500, None, align), "Date")

    def qr(self, x, y, s, data="https://example.com", name="QR code"):
        return self.add("qr", x, y, s, s, {"data": data}, {"fill": "#ffffff", "padding": self.px(14), "radius": self.px(12)}, name)

    def ticker(self, y, h, text="Add your announcements here", datasource=False):
        props = {"text": text, "speed": 110, "separator": "   •   "}
        if datasource:
            props.update({"datasource_id": None, "fallback": text})
        return self.add("ticker", 0, y, self.w, h, props,
                        self.tstyle(h * 0.42 / self.u, self.t.accent_text, 600, None, fill=self.t.accent), "Ticker")

    # ------------------------------------------------------------ layout
    def header(self, title, sub=None, clock=True, band=False):
        """A title row across the top. Returns the y where content can start.

        Landscape puts the clock and date beside the title. Portrait screens are too narrow for
        that, so the title gets the full width and the clock sits on the line below it."""
        m = self.m
        col = self.t.accent_text if band else self.t.text
        muted = self.t.accent_text if band else self.t.muted
        full = self.w - 2 * m
        if self.portrait:
            th, rh = self.px(118), self.px(70)
            hh = th + rh
            if band:
                self.rect(0, 0, self.w, hh + m * 0.6, self.t.accent, name="Header band")
            self.display(m, m * 0.6, full, th, title, 92, col)
            row_y = m * 0.6 + th
            cw = self.px(240) if clock else 0
            if sub:
                self.text(m, row_y, full - cw, rh, sub, 34, muted, 500)
            if clock:
                self.clock(self.w - m - cw, row_y, cw, rh, 52, color=col)
        else:
            hh = self.px(150)
            if band:
                self.rect(0, 0, self.w, hh + m * 0.6, self.t.accent, name="Header band")
            tw = full - (self.px(420) if clock else 0)
            self.display(m, m * 0.6, tw, hh * 0.62, title, 84, col)
            if sub:
                self.text(m, m * 0.6 + hh * 0.62, tw, hh * 0.32, sub, 34, muted, 500)
            if clock:
                self.clock(self.w - m - self.px(400), m * 0.6, self.px(400), hh * 0.6, 76, color=col)
                self.date(self.w - m - self.px(520), m * 0.6 + hh * 0.6, self.px(520), hh * 0.32, 30, color=muted)
        return round(m * 0.6 + hh + m * (0.9 if band else 0.4))

    def split(self, x, y, w, h, ratios, gap=None, along=None):
        """Split a box along its long side (or `along`='h'|'v'). Returns boxes."""
        gap = self.m * 0.6 if gap is None else gap
        horiz = (w >= h) if along is None else along == "h"
        total = sum(ratios)
        span = (w if horiz else h) - gap * (len(ratios) - 1)
        out, pos = [], x if horiz else y
        for r in ratios:
            size = span * r / total
            out.append((pos, y, size, h) if horiz else (x, pos, w, size))
            pos += size + gap
        return out

    def grid(self, x, y, w, h, n, cols=None, gap=None):
        gap = self.m * 0.5 if gap is None else gap
        cols = cols or (n if n <= 3 else (2 if self.portrait else min(4, n)))
        rows = (n + cols - 1) // cols
        cw, ch = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
        return [(x + (i % cols) * (cw + gap), y + (i // cols) * (ch + gap), cw, ch) for i in range(n)]


@dataclass
class Blueprint:
    key: str
    name: str
    purpose: str
    category: str
    description: str
    themes: list[str]
    build: Callable[[Canvas], None]
    tags: list[str] = field(default_factory=list)
    needs: list[str] = field(default_factory=list)     # data source kinds that make it come alive
    duration: int = 15000
    orientations: tuple[str, ...] = ("landscape", "portrait")


BLUEPRINTS: list[Blueprint] = []


def blueprint(key, name, purpose, category, description, themes, tags=(), needs=(), duration=15000,
              orientations=("landscape", "portrait")):
    def deco(fn):
        BLUEPRINTS.append(Blueprint(key, name, purpose, category, description, list(themes), fn, list(tags), list(needs),
                                    duration, orientations))
        return fn
    return deco


# =================================================================== MENU BOARDS
CAFE = [{"title": "Coffee", "items": [
    {"name": "Flat white", "description": "Double ristretto, silky milk", "price": "5.20"},
    {"name": "Long black", "price": "4.60"},
    {"name": "Cappuccino", "description": "With cocoa", "price": "5.20"},
    {"name": "Iced latte", "description": "Over ice, choice of milk", "price": "6.20"},
    {"name": "Chai latte", "description": "House-spiced", "price": "5.60", "tags": "GF"}]},
    {"title": "Kitchen", "items": [
        {"name": "Smashed avocado", "description": "Sourdough, feta, lemon", "price": "18.50", "tags": "V"},
        {"name": "Big breakfast", "description": "Eggs, bacon, mushrooms, toast", "price": "24.00"},
        {"name": "Banana bread", "description": "Toasted, whipped butter", "price": "7.50", "tags": "V"},
        {"name": "Acai bowl", "description": "Granola, berries, coconut", "price": "16.00", "tags": "VG GF"}]}]
BURGER = [{"title": "Burgers", "items": [
    {"name": "The Classic", "description": "Beef, cheddar, pickles, house sauce", "price": "16"},
    {"name": "Double Smash", "description": "Two patties, double cheese", "price": "21"},
    {"name": "Crispy Chicken", "description": "Buttermilk fried, slaw, chipotle mayo", "price": "18"},
    {"name": "Garden", "description": "Plant patty, tomato, lettuce", "price": "17", "tags": "VG"}]},
    {"title": "Sides", "items": [
        {"name": "Chips", "price": "6"}, {"name": "Sweet potato fries", "price": "8"},
        {"name": "Onion rings", "price": "8"}, {"name": "Thickshake", "description": "Vanilla, chocolate or caramel", "price": "9"}]}]
BAR = [{"title": "On tap", "items": [
    {"name": "Pale ale", "description": "Local brewery, 4.8%", "price": "12"},
    {"name": "Lager", "description": "Crisp, 4.5%", "price": "11"},
    {"name": "Hazy IPA", "description": "Tropical, 6.2%", "price": "14"}]},
    {"title": "Cocktails", "items": [
        {"name": "Espresso martini", "price": "21"}, {"name": "Spritz", "description": "Aperitivo, prosecco, soda", "price": "18"},
        {"name": "Margarita", "description": "Tequila, lime, salt", "price": "20"}, {"name": "Negroni", "price": "21"}]}]


def _menu(c: Canvas, sections, box, cols=None, size=38):
    x, y, w, h = box
    c.add("menu", x, y, w, h, {"currency": "$", "columns": cols or (1 if w < 1100 * c.u else 2), "accent": c.t.accent,
                               "sections": sections, "leaders": True, "show_description": True,
                               "heading_color": c.t.accent, "price_color": c.t.accent},
          c.tstyle(size, weight=500), "Menu")


@blueprint("menu-classic", "Classic menu board", "menu", "Menus",
           "Two sections with prices, descriptions and dietary tags; edit items in the inspector",
           ["espresso", "chalk", "fresh"], ["menu", "cafe", "restaurant", "prices"])
def _(c: Canvas):
    top = c.header("Today's menu", "Order at the counter", clock=False)
    _menu(c, CAFE, (c.m, top, c.w - 2 * c.m, c.h - top - c.m), cols=1 if c.portrait else 2)


@blueprint("menu-hero", "Menu with hero photo", "menu", "Menus",
           "Large food photo beside the menu, with a price badge for the signature item",
           ["signal", "espresso"], ["menu", "burger", "photo"])
def _(c: Canvas):
    a, b = c.split(0, 0, c.w, c.h, [5, 6] if not c.portrait else [4, 6], gap=0)
    c.image(*a, name="Hero photo")
    bx, by, bw, bh = a
    s = c.px(260)
    c.add("shape", bx + bw - s - c.m * 0.6, by + bh - s - c.m * 0.6, s, s, {"shape": "ellipse"}, {"fill": c.t.accent}, "Price badge")
    c.display(bx + bw - s - c.m * 0.6, by + bh - s - c.m * 0.6, s, s, "$16", 96, c.t.accent_text, "center", "Badge price")
    x, y, w, h = b
    c.display(x + c.m, y + c.m * 0.8, w - 2 * c.m, c.px(130), "Burgers & sides", 96)
    _menu(c, BURGER, (x + c.m, y + c.m * 0.8 + c.px(160), w - 2 * c.m, h - c.m * 1.8 - c.px(160)), cols=1)


@blueprint("menu-specials", "Three specials", "menu", "Menus",
           "Three featured dishes with photos and prices; good for lunch specials or a window",
           ["fresh", "espresso", "signal"], ["menu", "specials", "photo"])
def _(c: Canvas):
    top = c.header("Lunch specials", "Served 11:30 to 2:30", clock=False)
    for i, box in enumerate(c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [1, 1, 1], along="v" if c.portrait else "h")):
        x, y, w, h = box
        name, price, desc = [("Roast pumpkin salad", "$17", "Feta, pepitas, honey dressing"),
                             ("Chicken laksa", "$22", "Coconut broth, rice noodles"),
                             ("Fish of the day", "$28", "Seasonal greens, lemon butter")][i]
        if c.portrait:
            img_w = w * 0.42
            c.image(x, y, img_w, h, f"Photo {i + 1}", radius=18)
            c.display(x + img_w + c.m * 0.6, y + h * 0.12, w - img_w - c.m * 0.6, h * 0.34, name, 54)
            c.text(x + img_w + c.m * 0.6, y + h * 0.46, w - img_w - c.m * 0.6, h * 0.2, desc, 32, c.t.muted)
            c.display(x + img_w + c.m * 0.6, y + h * 0.68, w - img_w - c.m * 0.6, h * 0.24, price, 72, c.t.accent)
        else:
            c.image(x, y, w, h * 0.55, f"Photo {i + 1}", radius=18)
            c.display(x, y + h * 0.6, w, h * 0.14, name, 48)
            c.text(x, y + h * 0.74, w, h * 0.1, desc, 30, c.t.muted)
            c.display(x, y + h * 0.85, w, h * 0.15, price, 64, c.t.accent)


@blueprint("menu-bar", "Bar and drinks list", "menu", "Menus",
           "Taps and cocktails with happy-hour strip; works well in portrait beside a bar",
           ["chalk", "neon", "espresso"], ["menu", "bar", "drinks", "happy hour"])
def _(c: Canvas):
    top = c.header("Drinks", None, clock=True)
    strip = c.px(120)
    _menu(c, BAR, (c.m, top, c.w - 2 * c.m, c.h - top - strip - c.m * 1.4), cols=1 if c.portrait else 2, size=40)
    c.rect(0, c.h - strip - c.m * 0.6, c.w, strip, c.t.accent, name="Happy hour strip")
    c.display(c.m, c.h - strip - c.m * 0.6, c.w - 2 * c.m, strip, "Happy hour 4 to 6 pm: $8 tap beers", 60 if not c.portrait else 44, c.t.accent_text, "center")


@blueprint("menu-price-list", "Service price list", "menu", "Menus",
           "Simple service and price list for salons, barbers, car washes and clinics",
           ["corporate", "fresh", "midnight"], ["menu", "services", "prices", "salon"])
def _(c: Canvas):
    top = c.header("Services", "Walk-ins welcome", clock=False)
    sections = [{"title": "Hair", "items": [{"name": "Cut and style", "price": "65"}, {"name": "Skin fade", "price": "45"},
                                            {"name": "Colour from", "price": "120"}, {"name": "Blow-dry", "price": "50"}]},
                {"title": "Extras", "items": [{"name": "Beard trim", "price": "25"}, {"name": "Treatment", "price": "30"},
                                              {"name": "Kids cut (under 12)", "price": "30"}]}]
    _menu(c, sections, (c.m, top, c.w - 2 * c.m, c.h - top - c.m), cols=1 if c.portrait else 2, size=44)


# =================================================================== INFO BOARDS
@blueprint("info-office", "Office information board", "info", "Information",
           "Clock, weather, announcements, news headlines and a ticker in one screen",
           ["corporate", "midnight", "harbour"], ["info", "office", "news", "weather"], ["weather", "rss"], 20000)
def _(c: Canvas):
    top = c.header("Good morning", "Here's what's on today")
    tick = c.px(90)
    main, side = c.split(c.m, top, c.w - 2 * c.m, c.h - top - tick - c.m * 1.2, [3, 2])
    x, y, w, h = main
    c.rect(x, y, w, h, radius=24, name="Announcements panel")
    p = c.m * 0.6
    c.text(x + p, y + p, w - 2 * p, c.px(60), "Announcements", 40, c.t.accent, 700)
    c.text(x + p, y + p + c.px(80), w - 2 * p, h - 2 * p - c.px(80),
           "Fire drill on Thursday at 10 am.\n\nTeam lunch Friday in the level 3 kitchen.\n\nWelcome to our new starters this week.",
           40, valign="top")
    sx, sy, sw, sh = side
    a, b = c.split(sx, sy, sw, sh, [1, 1], along="v")
    c.rect(*a, radius=24, name="Weather panel")
    c.add("weather", a[0] + p, a[1] + p, a[2] - 2 * p, a[3] - 2 * p, {"datasource_id": None, "mode": "current"},
          c.tstyle(38), "Weather")
    c.rect(*b, radius=24, name="News panel")
    c.add("rss", b[0] + p, b[1] + p, b[2] - 2 * p, b[3] - 2 * p, {"datasource_id": None, "rotate_s": 10, "show_summary": False},
          c.tstyle(36, weight=600), "Headlines")
    c.ticker(c.h - tick, tick)


@blueprint("info-school", "School and campus notices", "info", "Information",
           "Notices list, countdown to the next event and a quote of the day",
           ["fresh", "harbour"], ["info", "school", "campus", "countdown", "quote"])
def _(c: Canvas):
    top = c.header("Notices", "Week 6, Term 3")
    a, b = c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [3, 2])
    x, y, w, h = a
    c.rect(x, y, w, h, radius=24, name="Notices panel")
    p = c.m * 0.6
    notices = ["Athletics carnival: Friday, wear house colours", "Library closes at 3 pm on Wednesday",
               "Year 10 subject selection due Monday", "Lost property is outside the office"]
    for i, n in enumerate(notices):
        ny = y + p + i * (h - 2 * p) / len(notices)
        c.rect(x + p, ny + c.px(18), c.px(14), c.px(14), c.t.accent, radius=7, name="Bullet")
        c.text(x + p + c.px(40), ny, w - 2 * p - c.px(40), (h - 2 * p) / len(notices), n, 40, valign="top")
    bx, by, bw, bh = b
    t1, t2 = c.split(bx, by, bw, bh, [1, 1], along="v")
    c.rect(*t1, c.t.accent, radius=24, name="Countdown panel")
    c.text(t1[0] + p, t1[1] + p, t1[2] - 2 * p, c.px(60), "School holidays in", 36, c.t.accent_text, 600)
    c.add("countdown", t1[0] + p, t1[1] + p + c.px(70), t1[2] - 2 * p, t1[3] - 2 * p - c.px(70),
          {"target": "", "format": "words", "label": "", "done_text": "Enjoy the break!"},
          c.tstyle(64, c.t.accent_text, 800, stack(c.t.display)), "Countdown")
    c.add("quote", t2[0], t2[1], t2[2], t2[3], {"rotate_s": 30, "show_author": True},
          c.tstyle(40, weight=600, align="center"), "Quote")


@blueprint("info-reception", "Reception welcome", "welcome", "Welcome",
           "Large welcome with guest name, guest Wi-Fi QR code and the time",
           ["corporate", "midnight", "harbour"], ["welcome", "reception", "visitor", "wifi", "qr"])
def _(c: Canvas):
    m = c.m
    c.clock(c.w - m - c.px(420), m, c.px(420), c.px(110), 84)
    c.date(c.w - m - c.px(560), m + c.px(110), c.px(560), c.px(50), 32)
    hy = c.h * (0.28 if c.portrait else 0.26)
    c.text(m, hy, c.w - 2 * m, c.px(70), "Welcome", 44, c.t.accent, 700)
    c.display(m, hy + c.px(80), c.w - 2 * m, c.px(300 if c.portrait else 220), "Acme Partners and the Riverside team", 110)
    c.text(m, hy + c.px(80) + c.px(320 if c.portrait else 240), c.w - 2 * m, c.px(70), "Please sign in at reception. Your host will meet you shortly.", 40, c.t.muted)
    s = c.px(230)
    c.qr(m, c.h - m - s, s, "WIFI:T:WPA;S:Guest;P:changeme;;", "Wi-Fi QR")
    c.text(m + s + c.px(36), c.h - m - s, c.px(700), s, "Guest Wi-Fi\nScan to join", 40, weight=600)


@blueprint("info-hours", "Opening hours", "window", "Window signage",
           "Readable from the street: opening hours, phone number and a QR code to book",
           ["midnight", "corporate", "espresso"], ["window", "hours", "shopfront", "qr"])
def _(c: Canvas):
    top = c.header("We're open", None, clock=False)
    days = [("Monday to Friday", "7 am to 6 pm"), ("Saturday", "8 am to 4 pm"), ("Sunday", "9 am to 2 pm"), ("Public holidays", "Closed")]
    a, b = c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [3, 2])
    x, y, w, h = a
    rh = h / len(days)
    for i, (d, t) in enumerate(days):
        c.text(x, y + i * rh, w * 0.55, rh, d, 52, weight=600)
        c.text(x + w * 0.55, y + i * rh, w * 0.45, rh, t, 52, c.t.accent, 700, "right")
        if i:
            c.rect(x, y + i * rh, w, c.px(2), c.t.muted, name="Divider", opacity=0.3)
    bx, by, bw, bh = b
    s = min(bw, bh) * 0.6
    c.qr(bx + (bw - s) / 2, by + (bh - s) / 2 - c.px(40), s, "https://example.com/book")
    c.text(bx, by + (bh + s) / 2 - c.px(20), bw, c.px(70), "Scan to book online", 38, c.t.muted, align="center")


# =================================================================== WINDOW / RETAIL
@blueprint("window-sale", "Window sale", "window", "Window signage",
           "Huge percentage, two lines of copy and a QR code: built to be read from across the street",
           ["signal", "fresh", "safety"], ["window", "sale", "retail", "promotion"])
def _(c: Canvas):
    m = c.m
    c.rect(0, 0, c.w, c.h, c.t.accent, name="Colour field")
    c.display(m, c.h * (0.12 if c.portrait else 0.08), c.w - 2 * m, c.px(170), "End of season", 120, c.t.accent_text, "center")
    c.display(m, c.h * (0.22 if c.portrait else 0.22), c.w - 2 * m, c.h * (0.36 if c.portrait else 0.5), "50% off", 420 if not c.portrait else 330,
              c.t.accent_text, "center")
    c.text(m, c.h * (0.6 if c.portrait else 0.74), c.w - 2 * m, c.px(80), "Storewide. This weekend only.", 54, c.t.accent_text, 600, "center")
    s = c.px(220)
    c.qr(c.w / 2 - s / 2, c.h - m - s, s, "https://example.com/sale")


@blueprint("window-new-arrival", "New arrival", "window", "Window signage",
           "Full-bleed product photo with a short headline and a call to action",
           ["espresso", "midnight", "fresh"], ["window", "product", "retail", "photo"])
def _(c: Canvas):
    c.image(0, 0, c.w, c.h, "Product photo")
    bh = c.h * (0.3 if c.portrait else 0.36)
    c.rect(0, c.h - bh, c.w, bh, f"linear-gradient(0deg,{c.t.bg} 15%,rgba(0,0,0,0))", name="Shade")
    c.text(c.m, c.h - bh + c.px(40), c.w - 2 * c.m, c.px(60), "Just arrived", 38, c.t.accent, 700)
    c.display(c.m, c.h - bh + c.px(100), c.w - 2 * c.m, c.px(150), "The autumn collection", 110)
    c.text(c.m, c.h - c.m - c.px(60), c.w - 2 * c.m, c.px(60), "Come in and try it on", 40, c.t.muted)


@blueprint("window-property", "Property listing", "window", "Window signage",
           "Real estate window card: photo, price, features and a QR code to the listing",
           ["corporate", "midnight", "harbour"], ["window", "real estate", "property", "qr"])
def _(c: Canvas):
    a, b = c.split(0, 0, c.w, c.h, [6, 4] if not c.portrait else [5, 5], gap=0)
    c.image(*a, name="Property photo")
    x, y, w, h = b
    p = c.m
    c.text(x + p, y + p, w - 2 * p, c.px(50), "For sale", 34, c.t.accent, 700)
    c.display(x + p, y + p + c.px(60), w - 2 * p, c.px(150), "12 Riverbend Terrace, New Farm", 64)
    c.display(x + p, y + p + c.px(230), w - 2 * p, c.px(100), "Offers over $1.2M", 72, c.t.accent)
    c.text(x + p, y + p + c.px(350), w - 2 * p, c.px(60), "4 bed   2 bath   2 car   620 m²", 40, weight=600)
    c.text(x + p, y + p + c.px(420), w - 2 * p, c.px(110), "Open home Saturday 10:00 to 10:30", 36, c.t.muted, valign="top")
    s = c.px(200)
    c.qr(x + p, y + h - p - s, s, "https://example.com/listing")
    c.text(x + p + s + c.px(30), y + h - p - s, w - 2 * p - s - c.px(30), s, "Scan for photos, floor plan and price guide", 32, c.t.muted)


@blueprint("retail-flash", "Flash sale countdown", "promo", "Advertising",
           "Big countdown boxes for a limited-time offer",
           ["signal", "neon"], ["promotion", "countdown", "retail", "urgency"])
def _(c: Canvas):
    m = c.m
    c.display(m, c.h * 0.1, c.w - 2 * m, c.px(150), "Flash sale", 140, c.t.accent, "center")
    c.text(m, c.h * 0.1 + c.px(160), c.w - 2 * m, c.px(80), "30% off everything. Ends in", 52, align="center", weight=600)
    c.add("countdown", m, c.h * (0.36 if c.portrait else 0.42), c.w - 2 * m, c.px(300),
          {"target": "", "format": "boxes", "label": "", "done_text": "Sale over. Thanks for shopping!"},
          c.tstyle(150, weight=800, family=stack(c.t.display), align="center"), "Countdown")
    c.text(m, c.h - m - c.px(80), c.w - 2 * m, c.px(80), "In store and online", 44, c.t.muted, align="center")


@blueprint("promo-product", "Product promotion", "promo", "Advertising",
           "Product photo, price, three selling points and a call to action",
           ["fresh", "corporate", "signal", "espresso"], ["promotion", "product", "price"])
def _(c: Canvas):
    a, b = c.split(c.m, c.m, c.w - 2 * c.m, c.h - 2 * c.m, [1, 1])
    c.image(*a, "Product photo", radius=28)
    x, y, w, h = b
    c.text(x, y + h * 0.05, w, c.px(50), "New", 36, c.t.accent, 700)
    c.display(x, y + h * 0.1, w, h * 0.25, "Cold brew, bottled", 104)
    for i, pt in enumerate(["Steeped for 18 hours", "No added sugar", "Locally roasted beans"]):
        c.text(x, y + h * (0.4 + i * 0.09), w, h * 0.08, "✓  " + pt, 40, weight=500)
    c.display(x, y + h * 0.7, w, h * 0.15, "$6.50", 120, c.t.accent)
    c.rect(x, y + h * 0.88, min(w, c.px(520)), h * 0.12, c.t.accent, radius=60, name="Button")
    c.text(x, y + h * 0.88, min(w, c.px(520)), h * 0.12, "Ask at the counter", 38, c.t.accent_text, 700, "center")


# =================================================================== CONFERENCE / EVENTS
@blueprint("event-hype-countdown", "Conference countdown", "event", "Events",
           "Hype screen for the main stage: event name, countdown boxes and the hashtag",
           ["neon", "signal", "midnight"], ["conference", "hype", "countdown", "event", "keynote"])
def _(c: Canvas):
    m = c.m
    c.text(m, c.h * 0.12, c.w - 2 * m, c.px(60), "BUILD SUMMIT 2027", 44, c.t.accent, 700, "center", letterSpacing=8)
    c.display(m, c.h * 0.12 + c.px(80), c.w - 2 * m, c.px(320 if c.portrait else 200), "The keynote starts in", 120, align="center")
    c.add("countdown", m, c.h * (0.4 if c.portrait else 0.48), c.w - 2 * m, c.px(280),
          {"target": "", "format": "boxes", "label": "", "done_text": "We're live"},
          c.tstyle(150, weight=800, family=stack(c.t.display), align="center"), "Countdown")
    c.text(m, c.h - m - c.px(90), c.w - 2 * m, c.px(90), "#BuildSummit   Main hall   Wi-Fi: Summit-Guest", 44, c.t.muted, 600, "center")


@blueprint("event-speaker", "Speaker up next", "event", "Events",
           "Speaker photo, name, talk title, time and room",
           ["neon", "midnight", "corporate"], ["conference", "speaker", "event", "session"])
def _(c: Canvas):
    a, b = c.split(c.m, c.m, c.w - 2 * c.m, c.h - 2 * c.m, [2, 3] if not c.portrait else [1, 1])
    c.image(*a, "Speaker photo", radius=32)
    x, y, w, h = b
    c.text(x, y + h * 0.08, w, c.px(60), "Up next   11:30 am   Room A", 40, c.t.accent, 700)
    c.display(x, y + h * 0.2, w, h * 0.32, "Designing for screens people walk past", 92)
    c.text(x, y + h * 0.58, w, c.px(70), "Priya Raman", 56, weight=700)
    c.text(x, y + h * 0.58 + c.px(80), w, c.px(60), "Head of Design, Northwind", 38, c.t.muted)
    c.add("countdown", x, y + h * 0.82, w, h * 0.14, {"target": "", "format": "words", "label": "Starts in ", "done_text": "Now on"},
          c.tstyle(44, c.t.accent, 700), "Starts in")


@blueprint("event-agenda", "Event agenda", "event", "Events",
           "Today's sessions from a calendar feed (iCal, Microsoft 365 or Google) with now and next",
           ["midnight", "neon", "corporate"], ["conference", "agenda", "schedule", "calendar"], ["ical", "ms_graph"], 20000)
def _(c: Canvas):
    top = c.header("Today's program", "Main hall and breakout rooms")
    a, b = c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [2, 3])
    c.rect(*a, c.t.accent, radius=24, name="Now panel")
    p = c.m * 0.6
    c.add("calendar", a[0] + p, a[1] + p, a[2] - 2 * p, a[3] - 2 * p,
          {"datasource_id": None, "mode": "now_next", "free_text": "Break", "busy_text": "Now on", "state_colors": False},
          c.tstyle(46, c.t.accent_text, 700), "Now and next")
    c.add("calendar", *b, {"datasource_id": None, "max": 7, "show_location": True}, c.tstyle(40), "Agenda")


@blueprint("event-sponsors", "Sponsor wall", "event", "Events",
           "Thank-you screen with tiers of sponsor logos",
           ["corporate", "midnight", "neon"], ["conference", "sponsors", "logos"])
def _(c: Canvas):
    top = c.header("Thank you to our sponsors", None, clock=False)
    gold_h = (c.h - top - c.m) * 0.42
    c.text(c.m, top, c.w - 2 * c.m, c.px(50), "Gold partners", 34, c.t.accent, 700)
    for i, box in enumerate(c.grid(c.m, top + c.px(70), c.w - 2 * c.m, gold_h - c.px(70), 2 if c.portrait else 3, cols=2 if c.portrait else 3)):
        c.rect(*box, radius=20, name=f"Gold slot {i + 1}")
        c.image(box[0] + c.px(30), box[1] + c.px(30), box[2] - c.px(60), box[3] - c.px(60), f"Gold logo {i + 1}")
    y2 = top + gold_h + c.m * 0.5
    c.text(c.m, y2, c.w - 2 * c.m, c.px(50), "Supporting partners", 34, c.t.muted, 700)
    for i, box in enumerate(c.grid(c.m, y2 + c.px(70), c.w - 2 * c.m, c.h - y2 - c.px(70) - c.m, 8, cols=2 if c.portrait else 4)):
        c.rect(*box, radius=16, name=f"Partner slot {i + 1}")
        c.image(box[0] + c.px(20), box[1] + c.px(20), box[2] - c.px(40), box[3] - c.px(40), f"Partner logo {i + 1}")


@blueprint("event-social-wall", "Social wall", "social", "Social",
           "Live posts from Instagram, LinkedIn, X or YouTube with your hashtag",
           ["neon", "fresh", "midnight"], ["social", "instagram", "hashtag", "conference"], ["instagram", "linkedin", "x"], 30000)
def _(c: Canvas):
    top = c.header("#BuildSummit", "Tag us to appear on screen", clock=False)
    c.add("social", c.m, top, c.w - 2 * c.m, c.h - top - c.m,
          {"datasource_id": None, "rotate_s": 12, "layout": "card" if c.portrait else "grid", "show_image": True},
          c.tstyle(36), "Social feed")


@blueprint("event-welcome", "Event welcome", "event", "Events",
           "Arrivals screen: event name, registration directions and a QR code for the app",
           ["neon", "signal", "harbour"], ["conference", "welcome", "registration", "qr"])
def _(c: Canvas):
    m = c.m
    c.text(m, c.h * 0.14, c.w - 2 * m, c.px(60), "Welcome to", 48, c.t.accent, 700)
    c.display(m, c.h * 0.14 + c.px(70), c.w - 2 * m, c.px(380 if c.portrait else 260), "Build Summit 2027", 170)
    c.text(m, c.h * (0.48 if c.portrait else 0.56), c.w - 2 * m, c.px(130), "Registration is on your left.\nKeynote at 9:30 in the main hall.", 48, weight=500, valign="top")
    s = c.px(240)
    c.qr(c.w - m - s, c.h - m - s, s, "https://example.com/app")
    c.text(m, c.h - m - s, c.w - 2 * m - s - c.px(40), s, "Get the event app for the program and maps", 40, c.t.muted, align="right")


# =================================================================== WAYFINDING
@blueprint("wayfinding-directions", "Directions board", "wayfinding", "Wayfinding",
           "Arrows point the right way for each screen automatically, from the site's destinations and the screen's facing",
           ["midnight", "corporate", "harbour"], ["wayfinding", "directions", "arrows", "directory"])
def _(c: Canvas):
    top = c.header("You are here: Ground floor lobby", None)
    c.add("wayfinding", c.m, top, c.w - 2 * c.m, c.h - top - c.m,
          {"max": 7 if c.portrait else 6, "show_distance": True, "arrow_color": c.t.accent},
          c.tstyle(54, weight=600), "Directions")


@blueprint("wayfinding-single", "Single direction sign", "wayfinding", "Wayfinding",
           "One destination with a large arrow, for corridors and event rooms",
           ["safety", "midnight", "neon"], ["wayfinding", "arrow", "room"])
def _(c: Canvas):
    m = c.m
    c.add("wayfinding", m, m, c.w - 2 * m, c.h - 2 * m,
          {"mode": "single", "destination": "", "arrow_color": c.t.accent}, c.tstyle(96, weight=800, align="center",
                                                                                     family=stack(c.t.display)), "Direction")


@blueprint("wayfinding-touch", "Interactive directory", "wayfinding", "Wayfinding",
           "Touch kiosk: tap a category to open a panel with directions; returns to the start after 30 seconds",
           ["midnight", "corporate"], ["wayfinding", "touch", "kiosk", "interactive"])
def _(c: Canvas):
    top = c.header("Where would you like to go?", "Tap a button", clock=False)
    cats = ["Shops", "Food", "Toilets", "Parking"]
    boxes = c.grid(c.m, top, c.w - 2 * c.m, (c.h - top - c.m) * (0.45 if c.portrait else 0.55), 4, cols=2 if c.portrait else 4)
    pop_x, pop_y = c.m, top + (c.h - top - c.m) * (0.5 if c.portrait else 0.6)
    pop_w, pop_h = c.w - 2 * c.m, c.h - pop_y - c.m
    for i, (cat, box) in enumerate(zip(cats, boxes)):
        pid = f"pop{i}"
        btn = c.rect(*box, c.t.accent, radius=28, name=f"{cat} button")
        lab = c.text(*box, cat, 64, c.t.accent_text, 800, "center", name=f"{cat} label")
        btn["actions"] = [{"do": "show", "target": pid}] + [{"do": "hide", "target": f"pop{j}"} for j in range(4) if j != i]
        lab["actions"] = btn["actions"]
        panel = c.rect(pop_x, pop_y, pop_w, pop_h, radius=28, name=f"{cat} panel")
        panel["id"] = pid
        panel["props"]["start_hidden"] = True
        c.add("wayfinding", pop_x + c.m * 0.5, pop_y + c.m * 0.5, pop_w - c.m, pop_h - c.m,
              {"max": 4, "category": cat.lower(), "show_distance": True, "arrow_color": c.t.accent, "start_hidden": True},
              c.tstyle(46, weight=600), f"{cat} directions")["id"] = f"pop{i}d"
        btn["actions"] += [{"do": "show", "target": f"pop{i}d"}] + [{"do": "hide", "target": f"pop{j}d"} for j in range(4) if j != i]
        lab["actions"] = btn["actions"]


# =================================================================== ROOMS
@blueprint("room-status", "Meeting room sign", "room", "Rooms",
           "Free or busy at a glance from the room's calendar, with the next bookings",
           ["midnight", "corporate", "fresh"], ["room", "meeting", "booking", "calendar"], ["ms_graph", "ical"], 30000)
def _(c: Canvas):
    m = c.m
    c.display(m, m, c.w - 2 * m - c.px(300), c.px(120), "Boardroom", 90)
    c.clock(c.w - m - c.px(300), m, c.px(300), c.px(120), 72)
    a, b = c.split(m, m + c.px(160), c.w - 2 * m, c.h - 2 * m - c.px(160), [3, 2])
    c.rect(*a, c.t.accent, radius=28, name="Status panel")
    p = m * 0.7
    c.add("calendar", a[0] + p, a[1] + p, a[2] - 2 * p, a[3] - 2 * p,
          {"datasource_id": None, "mode": "now_next", "free_text": "Available", "busy_text": "In use", "state_colors": False},
          c.tstyle(64, c.t.accent_text, 800, stack(c.t.display)), "Room status")
    c.add("calendar", *b, {"datasource_id": None, "max": 4}, c.tstyle(38), "Next bookings")


@blueprint("room-overview", "Rooms overview", "room", "Rooms",
           "Several rooms on one screen for a lobby or lift landing",
           ["midnight", "corporate"], ["room", "booking", "lobby", "calendar"], ["ms_graph", "ical"], 30000)
def _(c: Canvas):
    top = c.header("Meeting rooms", "Level 4")
    for i, box in enumerate(c.grid(c.m, top, c.w - 2 * c.m, c.h - top - c.m, 6, cols=2 if c.portrait else 3)):
        x, y, w, h = box
        c.rect(x, y, w, h, radius=22, name=f"Room {i + 1} panel")
        p = c.m * 0.45
        c.text(x + p, y + p, w - 2 * p, c.px(60), ["Boardroom", "Harbour", "Garden", "Studio", "Focus 1", "Focus 2"][i], 44, weight=700)
        c.add("calendar", x + p, y + p + c.px(70), w - 2 * p, h - 2 * p - c.px(70),
              {"datasource_id": None, "mode": "now_next", "free_text": "Free", "busy_text": "Busy"},
              c.tstyle(34, weight=600), f"Room {i + 1} status")


# =================================================================== KPI / DATA
@blueprint("kpi-leaderboard", "Sales leaderboard", "kpi", "Data and KPIs",
           "Top performers from Salesforce, a Google Sheet or any JSON source, with headline numbers",
           ["midnight", "signal", "neon"], ["kpi", "sales", "salesforce", "leaderboard"], ["salesforce", "google_sheet", "json"], 30000)
def _(c: Canvas):
    top = c.header("This month", "Sales leaderboard")
    stats_h = c.px(240)
    for i, box in enumerate(c.grid(c.m, top, c.w - 2 * c.m, stats_h, 3, cols=3)):
        c.rect(*box, radius=22, name=f"Stat {i + 1} panel")
        lab, path = [("Closed won", "closed_won"), ("Pipeline", "pipeline"), ("Deals", "deals")][i]
        c.add("datavalue", box[0], box[1] + c.px(20), box[2], box[3] * 0.6,
              {"datasource_id": None, "path": path, "prefix": "$" if i < 2 else "", "fallback": "--"},
              c.tstyle(92 if not c.portrait else 64, c.t.accent, 800, stack(c.t.display), "center"), lab)
        c.text(box[0], box[1] + box[3] * 0.65, box[2], box[3] * 0.3, lab, 32, c.t.muted, 600, "center")
    ty = top + stats_h + c.m * 0.6
    c.add("datatable", c.m, ty, c.w - 2 * c.m, c.h - ty - c.m,
          {"datasource_id": None, "columns": ["Name", "Deals", "Amount"], "max_rows": 10 if c.portrait else 6},
          c.tstyle(40, headerFill=c.t.accent, rowFill="rgba(255,255,255,0.05)"), "Leaderboard")


@blueprint("kpi-dashboard", "KPI dashboard", "kpi", "Data and KPIs",
           "Four live numbers and a table; connect any data source",
           ["corporate", "midnight", "harbour"], ["kpi", "dashboard", "metrics"], ["json", "google_sheet", "salesforce"], 30000)
def _(c: Canvas):
    top = c.header("Operations", "Updated live")
    sh = (c.h - top - c.m) * (0.45 if c.portrait else 0.4)
    for i, box in enumerate(c.grid(c.m, top, c.w - 2 * c.m, sh, 4, cols=2 if c.portrait else 4)):
        lab = ["Orders today", "On-time rate", "Open tickets", "Customer score"][i]
        c.rect(*box, radius=22, name=f"{lab} panel")
        c.add("datavalue", box[0], box[1] + box[3] * 0.1, box[2], box[3] * 0.55,
              {"datasource_id": None, "path": ["orders", "on_time", "tickets", "csat"][i], "suffix": ["", "%", "", "/5"][i], "fallback": "--"},
              c.tstyle(96, c.t.accent, 800, stack(c.t.display), "center"), lab)
        c.text(box[0], box[1] + box[3] * 0.68, box[2], box[3] * 0.25, lab, 32, c.t.muted, 600, "center")
    ty = top + sh + c.m * 0.6
    c.add("datatable", c.m, ty, c.w - 2 * c.m, c.h - ty - c.m, {"datasource_id": None, "columns": [], "max_rows": 8},
          c.tstyle(36, headerFill=c.t.surface, rowFill="rgba(127,127,127,0.08)"), "Table")


# =================================================================== SAFETY / WORKPLACE
@blueprint("safety-days", "Days without incident", "safety", "Safety",
           "Count-up from the last incident date, with a safety message",
           ["safety", "midnight"], ["safety", "count-up", "workplace", "incident"])
def _(c: Canvas):
    m = c.m
    c.rect(0, 0, c.w, c.px(30), c.t.accent, name="Hazard stripe top")
    c.rect(0, c.h - c.px(30), c.w, c.px(30), c.t.accent, name="Hazard stripe bottom")
    c.add("countup", m, c.h * (0.18 if c.portrait else 0.12), c.w - 2 * m, c.h * (0.36 if c.portrait else 0.48),
          {"start": "", "format": "days", "label": ""}, c.tstyle(420 if not c.portrait else 380, c.t.accent, 900, stack(c.t.display), "center"), "Days")
    c.display(m, c.h * (0.56 if c.portrait else 0.62), c.w - 2 * m, c.px(130), "Days without a lost-time injury", 88, align="center")
    c.text(m, c.h - m - c.px(110), c.w - 2 * m, c.px(80), "Report every hazard. Look out for each other.", 44, c.t.muted, 600, "center")


@blueprint("safety-ppe", "PPE required", "safety", "Safety",
           "Site entry reminder listing the protective equipment required",
           ["safety", "corporate"], ["safety", "ppe", "site", "warehouse"])
def _(c: Canvas):
    top = c.header("PPE required beyond this point", None, clock=False, band=True)
    items = ["Hard hat", "Hi-vis vest", "Safety boots", "Eye protection", "Hearing protection", "Gloves"]
    for i, box in enumerate(c.grid(c.m, top, c.w - 2 * c.m, c.h - top - c.m, 6, cols=2 if c.portrait else 3)):
        c.rect(*box, radius=24, name=f"{items[i]} tile")
        s = min(box[2], box[3]) * 0.38
        c.add("shape", box[0] + box[2] / 2 - s / 2, box[1] + box[3] * 0.15, s, s, {"shape": "ellipse"}, {"fill": c.t.accent}, "Icon disc")
        c.display(box[0] + box[2] / 2 - s / 2, box[1] + box[3] * 0.15, s, s, str(i + 1), 80, c.t.accent_text, "center", "Icon number")
        c.text(box[0], box[1] + box[3] * 0.62, box[2], box[3] * 0.3, items[i], 48, weight=700, align="center")


@blueprint("emergency-procedures", "Evacuation procedure", "safety", "Safety",
           "Static evacuation steps and assembly point (live alerts use Emergency messages instead)",
           ["safety"], ["emergency", "evacuation", "procedure", "safety"])
def _(c: Canvas):
    top = c.header("In an emergency", "Follow the instructions of wardens", clock=False, band=True)
    steps = ["Stop work and stay calm", "Leave by the nearest exit; do not use lifts", "Help visitors and anyone who needs assistance",
             "Go to the assembly point: front car park", "Wait for the all-clear from a warden"]
    rh = (c.h - top - c.m) / len(steps)
    for i, s in enumerate(steps):
        y = top + i * rh
        d = rh * 0.7
        c.add("shape", c.m, y + (rh - d) / 2, d, d, {"shape": "ellipse"}, {"fill": c.t.accent}, f"Step {i + 1} disc")
        c.display(c.m, y + (rh - d) / 2, d, d, str(i + 1), 64, c.t.accent_text, "center", f"Step {i + 1}")
        c.text(c.m + d + c.m * 0.5, y, c.w - 3 * c.m - d, rh, s, 50, weight=600)


@blueprint("workplace-celebrations", "Celebrations", "info", "Information",
           "Birthdays, work anniversaries and welcomes with photos",
           ["fresh", "neon", "harbour"], ["celebration", "birthday", "staff", "culture"])
def _(c: Canvas):
    top = c.header("Celebrations this week", None, clock=False)
    people = [("Sam Lee", "Happy birthday"), ("Jordan Park", "5 years with us"), ("Alex Moreno", "Welcome to the team")]
    for i, box in enumerate(c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [1, 1, 1])):
        x, y, w, h = box
        c.rect(x, y, w, h, radius=28, name=f"Card {i + 1}")
        if c.portrait:
            s = h * 0.75
            c.image(x + h * 0.12, y + h * 0.12, s, s, f"Photo {i + 1}", radius=int(s / c.u / 2))
            c.text(x + s + h * 0.3, y + h * 0.2, w - s - h * 0.4, h * 0.3, people[i][0], 52, weight=700)
            c.text(x + s + h * 0.3, y + h * 0.5, w - s - h * 0.4, h * 0.3, people[i][1], 40, c.t.accent, 600)
        else:
            s = w * 0.6
            c.image(x + (w - s) / 2, y + h * 0.08, s, s, f"Photo {i + 1}", radius=int(s / c.u / 2))
            c.text(x, y + h * 0.08 + s + c.px(30), w, c.px(70), people[i][0], 50, weight=700, align="center")
            c.text(x, y + h * 0.08 + s + c.px(100), w, c.px(60), people[i][1], 38, c.t.accent, 600, "center")


# =================================================================== AMBIENT / MEDIA
@blueprint("quote-of-the-day", "Quote of the day", "ambient", "Ambient",
           "Rotating motivational quotes over a photo or colour",
           ["espresso", "midnight", "fresh", "harbour"], ["quote", "motivation", "ambient"])
def _(c: Canvas):
    c.image(0, 0, c.w, c.h, "Background photo")
    c.rect(0, 0, c.w, c.h, "rgba(0,0,0,0.45)", name="Shade")
    c.add("quote", c.m * 1.5, c.h * 0.2, c.w - 3 * c.m, c.h * 0.6, {"rotate_s": 20, "show_author": True, "author_color": c.t.accent},
          c.tstyle(76 if not c.portrait else 66, "#ffffff", 600, stack(c.t.display), "center"), "Quote")


@blueprint("clock-ambient", "Clock and date", "ambient", "Ambient",
           "Analogue clock with the date and a short message: a calm idle screen",
           ["midnight", "espresso", "corporate"], ["clock", "ambient", "idle"])
def _(c: Canvas):
    s = min(c.w, c.h) * 0.62
    cx = (c.w - s) / 2 if c.portrait else c.w * 0.28 - s / 2
    cy = c.h * 0.22 if c.portrait else (c.h - s) / 2
    c.add("clock", cx, cy, s, s, {"style": "analog", "seconds": True, "accent": c.t.accent}, {"color": c.t.text}, "Analogue clock")
    if c.portrait:
        c.add("date", c.m, cy + s + c.m, c.w - 2 * c.m, c.px(90), {"style": "long"}, c.tstyle(60, weight=600, align="center"), "Date")
        c.text(c.m, cy + s + c.m + c.px(110), c.w - 2 * c.m, c.px(70), "Have a great day", 40, c.t.muted, align="center")
    else:
        c.add("date", c.w * 0.55, c.h * 0.38, c.w * 0.4, c.px(100), {"style": "long"}, c.tstyle(64, weight=600), "Date")
        c.text(c.w * 0.55, c.h * 0.38 + c.px(110), c.w * 0.4, c.px(70), "Have a great day", 44, c.t.muted)


@blueprint("weather-radar", "Weather and radar", "info", "Weather",
           "Live rain radar with current conditions and forecast",
           ["midnight", "harbour"], ["weather", "radar", "forecast"], ["weather"], 30000)
def _(c: Canvas):
    top = c.header("Weather", "Brisbane")
    a, b = c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [3, 2])
    c.add("radar", *a, {"latitude": -27.47, "longitude": 153.03, "zoom": 7, "refresh_s": 600}, {"radius": c.px(24)}, "Radar")
    c.rect(*b, radius=24, name="Forecast panel")
    p = c.m * 0.5
    c.add("weather", b[0] + p, b[1] + p, b[2] - 2 * p, b[3] - 2 * p, {"datasource_id": None, "mode": "forecast"}, c.tstyle(36), "Forecast")


@blueprint("media-youtube", "Video with caption", "media", "Media",
           "A YouTube video or channel's latest upload with a branded caption strip",
           ["midnight", "corporate", "signal"], ["youtube", "video", "media"], ["youtube"])
def _(c: Canvas):
    vh = c.w * 9 / 16 if c.portrait else c.h - c.px(200)
    vw = c.w if c.portrait else vh * 16 / 9
    vx = (c.w - vw) / 2
    vy = c.h * 0.22 if c.portrait else 0
    c.add("youtube", vx, vy, vw, vh, {"video_id": ""}, {}, "YouTube")
    if c.portrait:
        c.display(c.m, c.m, c.w - 2 * c.m, vy - 2 * c.m, "Watch: our year in review", 88)
        c.text(c.m, vy + vh + c.m, c.w - 2 * c.m, c.px(200), "Subscribe on YouTube for more stories from the team.", 44, c.t.muted, valign="top")
    else:
        c.rect(0, c.h - c.px(200), c.w, c.px(200), c.t.surface, name="Caption strip")
        c.display(c.m, c.h - c.px(200), c.w - 2 * c.m - c.px(400), c.px(200), "Watch: our year in review", 64)
        c.clock(c.w - c.m - c.px(360), c.h - c.px(200), c.px(360), c.px(200), 64)


@blueprint("media-slides", "Presentation with header", "media", "Media",
           "Google Slides or a PowerPoint file in the main area, with a title strip and clock",
           ["corporate", "midnight"], ["slides", "powerpoint", "google", "microsoft", "presentation"])
def _(c: Canvas):
    hh = c.px(130)
    c.rect(0, 0, c.w, hh, c.t.surface, name="Title strip")
    c.display(c.m, 0, c.w - 2 * c.m - c.px(360), hh, "Town hall", 64)
    c.clock(c.w - c.m - c.px(320), 0, c.px(320), hh, 60)
    sh = min(c.h - hh - 2 * c.m, (c.w - 2 * c.m) * 9 / 16)
    sw = sh * 16 / 9
    c.add("slides", (c.w - sw) / 2, hh + c.m, sw, sh, {"url": "", "slide_s": 10, "loop": True}, {}, "Google Slides")


@blueprint("media-fullscreen", "Full-screen photo with message", "media", "Media",
           "Edge-to-edge photo or video with a short message in the corner",
           ["midnight", "espresso", "fresh"], ["photo", "video", "brand", "ambient"])
def _(c: Canvas):
    c.add("video", 0, 0, c.w, c.h, {"media_id": None, "fit": "cover", "muted": True, "loop": True}, {}, "Background video")
    bh = c.px(300)
    c.rect(0, c.h - bh, c.w, bh, "linear-gradient(0deg,rgba(0,0,0,0.8),rgba(0,0,0,0))", name="Shade")
    c.display(c.m, c.h - bh + c.px(60), c.w - 2 * c.m, c.px(130), "Your headline here", 92, "#ffffff",
              anim={"in": "slide-up", "out": "none", "duration_ms": 700, "delay_ms": 400})
    c.text(c.m, c.h - c.px(110), c.w - 2 * c.m, c.px(70), "A short supporting line", 40, "#e4e4e7")


# =================================================================== SECTORS
@blueprint("gym-timetable", "Class timetable", "info", "Information",
           "Today's classes from a Google Sheet, with a motivational strip",
           ["signal", "neon", "fresh"], ["gym", "fitness", "timetable", "classes"], ["google_sheet", "json"], 20000)
def _(c: Canvas):
    top = c.header("Today's classes", None)
    strip = c.px(120)
    c.add("datatable", c.m, top, c.w - 2 * c.m, c.h - top - strip - c.m * 1.4,
          {"datasource_id": None, "columns": ["Time", "Class", "Coach", "Studio"], "max_rows": 12 if c.portrait else 7},
          c.tstyle(42, headerFill=c.t.accent, rowFill="rgba(255,255,255,0.06)"), "Timetable")
    c.rect(0, c.h - strip, c.w, strip, c.t.accent, name="Strip")
    c.display(c.m, c.h - strip, c.w - 2 * c.m, strip, "Show up. Work hard. Repeat.", 64, c.t.accent_text, "center")


@blueprint("health-waiting", "Waiting room", "info", "Information",
           "Now serving number from a push data source, with clinic notices and a calm quote",
           ["fresh", "harbour", "corporate"], ["healthcare", "clinic", "queue", "waiting room"], ["push", "json"], 20000)
def _(c: Canvas):
    top = c.header("Welcome to Riverside Clinic", None)
    a, b = c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [2, 3])
    c.rect(*a, c.t.accent, radius=28, name="Now serving panel")
    c.text(a[0], a[1] + a[3] * 0.08, a[2], a[3] * 0.15, "Now serving", 48, c.t.accent_text, 700, "center")
    c.add("datavalue", a[0], a[1] + a[3] * 0.25, a[2], a[3] * 0.55, {"datasource_id": None, "path": "now_serving", "fallback": "--"},
          c.tstyle(260, c.t.accent_text, 900, stack(c.t.display), "center"), "Ticket number")
    x, y, w, h = b
    c.text(x, y, w, h * 0.55, "Please let reception know if you have cold or flu symptoms.\n\nFlu vaccines are available now; ask your doctor.",
           40, valign="top")
    c.add("quote", x, y + h * 0.6, w, h * 0.4, {"rotate_s": 30, "show_author": True, "tag": "calm"}, c.tstyle(36, c.t.muted, 500, align="left"), "Quote")


@blueprint("hospitality-specials", "Chalkboard specials", "menu", "Menus",
           "Hand-lettered look for daily specials and happy hour",
           ["chalk"], ["menu", "specials", "pub", "cafe", "chalkboard"])
def _(c: Canvas):
    m = c.m
    c.display(m, m, c.w - 2 * m, c.px(170), "Today's specials", 130 if not c.portrait else 96, c.t.accent, "center")
    items = [("Slow-cooked lamb shoulder", "$32"), ("Market fish & chips", "$26"), ("Mushroom risotto", "$24"), ("Sticky date pudding", "$14")]
    rh = (c.h - m * 2 - c.px(200) - c.px(130)) / len(items)
    for i, (n, p) in enumerate(items):
        y = m + c.px(200) + i * rh
        c.display(m, y, c.w * 0.7 - m, rh, n, 70 if not c.portrait else 60)
        c.display(c.w * 0.7, y, c.w * 0.3 - m, rh, p, 76, c.t.accent, "right")
    c.text(m, c.h - m - c.px(110), c.w - 2 * m, c.px(110), "Ask about our gluten-free options", 44, c.t.muted, 500, "center")


@blueprint("transport-departures", "Departures board", "info", "Information",
           "Next departures from a JSON or Google Sheet source, for lobbies and campuses",
           ["midnight", "safety", "harbour"], ["transport", "departures", "bus", "shuttle"], ["json", "google_sheet"], 20000)
def _(c: Canvas):
    top = c.header("Next departures", "Shuttle and bus")
    c.add("datatable", c.m, top, c.w - 2 * c.m, c.h - top - c.m,
          {"datasource_id": None, "columns": ["Time", "Route", "Destination", "Stop"], "max_rows": 14 if c.portrait else 8},
          c.tstyle(46, weight=600, family=stack("Barlow Condensed"), headerFill=c.t.surface, rowFill="rgba(255,255,255,0.04)"), "Departures")


@blueprint("community-noticeboard", "Community noticeboard", "info", "Information",
           "Three notice cards with QR codes for libraries, councils, churches and clubs",
           ["fresh", "harbour", "corporate"], ["community", "notices", "events", "qr"])
def _(c: Canvas):
    top = c.header("What's on", "Community centre", clock=False)
    notes = [("Book club", "First Tuesday, 6 pm"), ("Kids' story time", "Saturdays, 10 am"), ("Seniors' tech help", "Wednesdays, 1 pm")]
    for i, box in enumerate(c.split(c.m, top, c.w - 2 * c.m, c.h - top - c.m, [1, 1, 1])):
        x, y, w, h = box
        c.rect(x, y, w, h, radius=24, name=f"Notice {i + 1}")
        p = c.m * 0.5
        s = min(w, h) * (0.32 if c.portrait else 0.36)
        c.text(x + p, y + p, w - 2 * p - (s if c.portrait else 0), c.px(70), notes[i][0], 50, weight=700)
        c.text(x + p, y + p + c.px(80), w - 2 * p - (s if c.portrait else 0), c.px(60), notes[i][1], 38, c.t.accent, 600)
        c.qr(x + w - p - s, y + h - p - s, s, "https://example.com/events")
