"""Point-of-sale menus: prices and sold-out items from Square, Shopify and Lightspeed Retail
(X-Series). Each fetcher returns the menu-board row format the menu widget already reads:

    {"rows": [{"section", "item", "description", "price", "available", "sku", "id"}],
     "currency": "AUD", "source": "square", "count": N}

Prices are decimal strings ("4.50") so the widget adds the currency symbol itself.
"""
from __future__ import annotations

import re
from decimal import Decimal
from html import unescape
from typing import Any

import httpx

SQUARE_VERSION = "2025-01-23"
SHOPIFY_VERSION = "2025-01"
MAX_PAGES = 50

# Tests replace this with an httpx.MockTransport.
transport: httpx.BaseTransport | None = None


def _client() -> httpx.Client:
    return httpx.Client(timeout=20, transport=transport, headers={"User-Agent": "SIGNMASTER menu sync"})


def _money(amount: Any, minor_units: bool = False) -> str:
    if amount is None or amount == "":
        return ""
    d = Decimal(str(amount))
    if minor_units:
        d = d / 100
    return f"{d:.2f}"


def _strip_html(s: str | None) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _result(rows: list[dict[str, Any]], currency: str, source: str) -> dict[str, Any]:
    rows.sort(key=lambda r: (r["section"].lower(), r["item"].lower()))
    return {"rows": rows, "currency": currency, "source": source, "count": len(rows)}


def _variant_label(item: str, variant: str, n: int) -> str:
    if n <= 1 or not variant or variant.lower() in ("regular", "default title", "default", item.lower()):
        return item
    return f"{item} ({variant})"


# ---------------------------------------------------------------- Square
def normalise_square(objects: list[dict[str, Any]], location_id: str = "") -> dict[str, Any]:
    cats = {o["id"]: (o.get("category_data") or {}).get("name", "") for o in objects if o.get("type") == "CATEGORY"}
    rows, currency = [], ""
    for o in objects:
        if o.get("type") != "ITEM" or o.get("is_deleted"):
            continue
        d = o.get("item_data") or {}
        if d.get("is_archived"):
            continue
        if location_id and not _square_present(o, location_id):
            continue
        cat_ids = [c.get("id") for c in d.get("categories") or []] or ([d["category_id"]] if d.get("category_id") else [])
        section = next((cats[c] for c in cat_ids if c in cats), "")
        variations = [v for v in d.get("variations") or [] if not v.get("is_deleted")]
        for v in variations:
            vd = v.get("item_variation_data") or {}
            if location_id and not _square_present(v, location_id):
                continue
            pm = vd.get("price_money") or {}
            currency = currency or pm.get("currency", "")
            sold = any(lo.get("sold_out") for lo in vd.get("location_overrides") or []
                       if not location_id or lo.get("location_id") == location_id)
            rows.append({"section": section, "item": _variant_label(d.get("name", ""), vd.get("name", ""), len(variations)),
                         "description": d.get("description_plaintext") or _strip_html(d.get("description")),
                         "price": _money(pm.get("amount"), minor_units=True), "available": not sold,
                         "sku": vd.get("sku") or "", "id": v.get("id")})
    return _result(rows, currency, "square")


def _square_present(o: dict[str, Any], loc: str) -> bool:
    if loc in (o.get("absent_at_location_ids") or []):
        return False
    return o.get("present_at_all_locations", True) or loc in (o.get("present_at_location_ids") or [])


def fetch_square(cfg: dict[str, Any]) -> dict[str, Any]:
    host = "connect.squareupsandbox.com" if cfg.get("sandbox") else "connect.squareup.com"
    headers = {"Authorization": f"Bearer {cfg['access_token']}", "Square-Version": SQUARE_VERSION}
    objects: list[dict[str, Any]] = []
    cursor = None
    with _client() as c:
        for _ in range(MAX_PAGES):
            params = {"types": "ITEM,CATEGORY"}
            if cursor:
                params["cursor"] = cursor
            r = c.get(f"https://{host}/v2/catalog/list", params=params, headers=headers)
            r.raise_for_status()
            j = r.json()
            objects += j.get("objects") or []
            cursor = j.get("cursor")
            if not cursor:
                break
    return normalise_square(objects, cfg.get("location_id") or "")


# ---------------------------------------------------------------- Shopify
SHOPIFY_QUERY = """
query Menu($after: String) {
  shop { currencyCode }
  products(first: 100, after: $after, query: "status:active") {
    pageInfo { hasNextPage endCursor }
    nodes {
      id title description productType
      collections(first: 1) { nodes { title } }
      variants(first: 50) { nodes { id title sku price inventoryQuantity inventoryPolicy inventoryItem { tracked } } }
    }
  }
}"""


def normalise_shopify(pages: list[dict[str, Any]], section_from: str = "product_type") -> dict[str, Any]:
    rows, currency = [], ""
    for page in pages:
        data = page.get("data") or {}
        currency = currency or ((data.get("shop") or {}).get("currencyCode") or "")
        for p in ((data.get("products") or {}).get("nodes") or []):
            cols = (p.get("collections") or {}).get("nodes") or []
            section = (cols[0]["title"] if cols else "") if section_from == "collection" else (p.get("productType") or "")
            variants = (p.get("variants") or {}).get("nodes") or []
            for v in variants:
                tracked = bool((v.get("inventoryItem") or {}).get("tracked"))
                sold = tracked and v.get("inventoryPolicy") == "DENY" and (v.get("inventoryQuantity") or 0) <= 0
                rows.append({"section": section, "item": _variant_label(p.get("title", ""), v.get("title", ""), len(variants)),
                             "description": _strip_html(p.get("description")), "price": _money(v.get("price")),
                             "available": not sold, "sku": v.get("sku") or "", "id": v.get("id")})
    return _result(rows, currency, "shopify")


def _shop_domain(shop: str) -> str:
    s = re.sub(r"^https?://", "", (shop or "").strip()).split("/")[0].lower()
    if not s.endswith(".myshopify.com"):
        s = s + ".myshopify.com"
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", s):
        raise ValueError("Shop must be your-store.myshopify.com")
    return s


def fetch_shopify(cfg: dict[str, Any]) -> dict[str, Any]:
    url = f"https://{_shop_domain(cfg['shop'])}/admin/api/{SHOPIFY_VERSION}/graphql.json"
    pages, after = [], None
    with _client() as c:
        for _ in range(MAX_PAGES):
            r = c.post(url, json={"query": SHOPIFY_QUERY, "variables": {"after": after}},
                       headers={"X-Shopify-Access-Token": cfg["access_token"]})
            r.raise_for_status()
            j = r.json()
            if j.get("errors"):
                raise ValueError(f"Shopify: {j['errors'][0].get('message', j['errors'])}")
            pages.append(j)
            info = ((j.get("data") or {}).get("products") or {}).get("pageInfo") or {}
            if not info.get("hasNextPage"):
                break
            after = info.get("endCursor")
    return normalise_shopify(pages, cfg.get("section_from") or "product_type")


# ---------------------------------------------------------------- Lightspeed Retail (X-Series)
def _first(d: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def normalise_lightspeed(products: list[dict[str, Any]], inventory: list[dict[str, Any]], outlet_id: str = "",
                         tax_inclusive: bool = True, currency: str = "") -> dict[str, Any]:
    stock: dict[str, float] = {}
    tracked: set[str] = set()
    for inv in inventory:
        if outlet_id and inv.get("outlet_id") != outlet_id:
            continue
        pid = inv.get("product_id")
        level = _first(inv, "inventory_level", "current_amount", "count")
        if pid is None or level is None:
            continue
        tracked.add(pid)
        stock[pid] = stock.get(pid, 0) + float(level)
    rows = []
    for p in products:
        if p.get("deleted_at") or p.get("active") is False or p.get("is_active") is False:
            continue
        price = _first(p, "price_including_tax", "price_excluding_tax") if tax_inclusive else \
            _first(p, "price_excluding_tax", "price_including_tax")
        ptype = p.get("product_type") or p.get("type")
        section = (ptype.get("name") if isinstance(ptype, dict) else ptype) or ""
        name = p.get("name") or ""
        variant = p.get("variant_name") or ""
        if variant and variant != name and not name.endswith(variant):
            name = f"{name} ({variant})" if not variant.startswith(name) else variant
        pid = p.get("id")
        rows.append({"section": section, "item": name, "description": _strip_html(p.get("description")),
                     "price": _money(price), "available": not (pid in tracked and stock.get(pid, 0) <= 0),
                     "sku": p.get("sku") or "", "id": pid})
    return _result(rows, currency, "lightspeed")


def _paged(c: httpx.Client, url: str, headers: dict[str, str]) -> list[dict[str, Any]]:
    out, after = [], 0
    for _ in range(MAX_PAGES):
        r = c.get(url, params={"page_size": 200, "after": after}, headers=headers)
        r.raise_for_status()
        j = r.json()
        data = j.get("data") or []
        out += data
        nxt = ((j.get("version") or {}).get("max"))
        if not data or nxt is None or nxt == after:
            break
        after = nxt
    return out


def fetch_lightspeed(cfg: dict[str, Any]) -> dict[str, Any]:
    prefix = re.sub(r"[^a-z0-9-]", "", str(cfg.get("domain_prefix") or "").lower())
    if not prefix:
        raise ValueError("Enter your Lightspeed store's domain prefix (the part before .retail.lightspeed.app)")
    base = f"https://{prefix}.retail.lightspeed.app/api/2.0"
    headers = {"Authorization": f"Bearer {cfg['access_token']}"}
    with _client() as c:
        products = _paged(c, base + "/products", headers)
        inventory = _paged(c, base + "/inventory", headers)
    return normalise_lightspeed(products, inventory, cfg.get("outlet_id") or "", cfg.get("tax_inclusive", True) is not False,
                                cfg.get("currency") or "")


FETCHERS = {"square": fetch_square, "shopify": fetch_shopify, "lightspeed": fetch_lightspeed}
