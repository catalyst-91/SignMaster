"""Point-of-sale menu sync: Square, Shopify and Lightspeed Retail on recorded-style responses."""
from __future__ import annotations

import json

import httpx
import pytest

from signmaster import pos

SQUARE = [
    {"type": "CATEGORY", "id": "C1", "category_data": {"name": "Coffee"}},
    {"type": "CATEGORY", "id": "C2", "category_data": {"name": "Kitchen"}},
    {"type": "ITEM", "id": "I1", "present_at_all_locations": True, "item_data": {
        "name": "Flat white", "description": "Double ristretto", "categories": [{"id": "C1"}],
        "variations": [{"type": "ITEM_VARIATION", "id": "V1", "item_variation_data": {
            "name": "Regular", "sku": "FW", "price_money": {"amount": 520, "currency": "AUD"}}}]}},
    {"type": "ITEM", "id": "I2", "present_at_all_locations": True, "item_data": {
        "name": "Latte", "category_id": "C1", "variations": [
            {"type": "ITEM_VARIATION", "id": "V2", "item_variation_data": {"name": "Small", "price_money": {"amount": 480, "currency": "AUD"}}},
            {"type": "ITEM_VARIATION", "id": "V3", "item_variation_data": {"name": "Large", "price_money": {"amount": 560, "currency": "AUD"},
             "location_overrides": [{"location_id": "L1", "sold_out": True}]}}]}},
    {"type": "ITEM", "id": "I3", "present_at_all_locations": False, "present_at_location_ids": ["L2"], "item_data": {
        "name": "Other shop only", "categories": [{"id": "C2"}], "variations": [{"type": "ITEM_VARIATION", "id": "V4",
        "item_variation_data": {"name": "Regular", "price_money": {"amount": 1000, "currency": "AUD"}}}]}},
    {"type": "ITEM", "id": "I4", "is_deleted": True, "item_data": {"name": "Gone"}},
    {"type": "ITEM", "id": "I5", "item_data": {"name": "Archived", "is_archived": True}},
]


def test_square_normalise():
    out = pos.normalise_square(SQUARE, "L1")
    by = {r["item"]: r for r in out["rows"]}
    assert out["currency"] == "AUD" and out["source"] == "square"
    assert by["Flat white"] == {"section": "Coffee", "item": "Flat white", "description": "Double ristretto",
                                "price": "5.20", "available": True, "sku": "FW", "id": "V1"}
    assert by["Latte (Small)"]["price"] == "4.80" and by["Latte (Small)"]["available"] is True
    assert by["Latte (Large)"]["available"] is False  # sold out at this location
    assert "Other shop only" not in by and "Gone" not in by and "Archived" not in by
    assert "Other shop only" in {r["item"] for r in pos.normalise_square(SQUARE)["rows"]}


def test_square_fetch_paginates(monkeypatch):
    calls = []

    def handler(req: httpx.Request):
        calls.append(req)
        assert req.headers["authorization"] == "Bearer sq0" and req.headers["square-version"]
        if "cursor" not in req.url.params:
            return httpx.Response(200, json={"objects": SQUARE[:3], "cursor": "next"})
        return httpx.Response(200, json={"objects": SQUARE[3:]})
    monkeypatch.setattr(pos, "transport", httpx.MockTransport(handler))
    out = pos.fetch_square({"access_token": "sq0", "location_id": "L1"})
    assert len(calls) == 2 and calls[0].url.host == "connect.squareup.com"
    assert out["count"] == 3


SHOPIFY_PAGE = {"data": {"shop": {"currencyCode": "AUD"}, "products": {"pageInfo": {"hasNextPage": False}, "nodes": [
    {"id": "P1", "title": "Croissant", "description": "<p>Butter, <b>flaky</b></p>", "productType": "Bakery",
     "collections": {"nodes": [{"title": "Morning"}]},
     "variants": {"nodes": [{"id": "PV1", "title": "Default Title", "sku": "CR", "price": "4.5", "inventoryQuantity": 0,
                             "inventoryPolicy": "DENY", "inventoryItem": {"tracked": True}}]}},
    {"id": "P2", "title": "Cookie", "description": "", "productType": "Bakery", "collections": {"nodes": []},
     "variants": {"nodes": [{"id": "PV2", "title": "Default Title", "sku": "", "price": "3.00", "inventoryQuantity": 0,
                             "inventoryPolicy": "CONTINUE", "inventoryItem": {"tracked": True}}]}}]}}}


def test_shopify_normalise_and_fetch(monkeypatch):
    out = pos.normalise_shopify([SHOPIFY_PAGE])
    by = {r["item"]: r for r in out["rows"]}
    assert by["Croissant"]["available"] is False and by["Croissant"]["price"] == "4.50"
    assert by["Croissant"]["description"] == "Butter, flaky"
    assert by["Cookie"]["available"] is True  # keeps selling when out of stock
    assert pos.normalise_shopify([SHOPIFY_PAGE], "collection")["rows"][0]["section"] in ("Morning", "")

    def handler(req: httpx.Request):
        assert req.url.host == "riverside-cafe.myshopify.com" and req.headers["x-shopify-access-token"] == "shpat"
        assert "products" in json.loads(req.content)["query"]
        return httpx.Response(200, json=SHOPIFY_PAGE)
    monkeypatch.setattr(pos, "transport", httpx.MockTransport(handler))
    assert pos.fetch_shopify({"shop": "https://riverside-cafe.myshopify.com/admin", "access_token": "shpat"})["count"] == 2
    with pytest.raises(ValueError):
        pos.fetch_shopify({"shop": "evil.example.com/x?", "access_token": "a"})


def test_lightspeed_normalise_and_fetch(monkeypatch):
    products = [
        {"id": "a", "name": "Muffin", "price_including_tax": 4.4, "price_excluding_tax": 4.0, "sku": "MF",
         "product_type": {"name": "Bakery"}, "active": True, "deleted_at": None},
        {"id": "b", "name": "Juice", "variant_name": "Orange", "price_including_tax": "6.00", "active": True},
        {"id": "c", "name": "Old", "price_including_tax": 1, "deleted_at": "2026-01-01T00:00:00Z"},
        {"id": "d", "name": "Hidden", "price_including_tax": 1, "active": False},
    ]
    inventory = [{"product_id": "a", "outlet_id": "O1", "inventory_level": 0},
                 {"product_id": "a", "outlet_id": "O2", "inventory_level": 5}]
    out = pos.normalise_lightspeed(products, inventory, "O1")
    by = {r["item"]: r for r in out["rows"]}
    assert set(by) == {"Muffin", "Juice (Orange)"}
    assert by["Muffin"]["price"] == "4.40" and by["Muffin"]["available"] is False and by["Muffin"]["section"] == "Bakery"
    assert pos.normalise_lightspeed(products, inventory, "", tax_inclusive=False)["rows"][1]["price"] == "4.00"
    assert {r["item"]: r for r in pos.normalise_lightspeed(products, inventory)["rows"]}["Muffin"]["available"] is True

    def handler(req: httpx.Request):
        assert req.url.host == "riverside.retail.lightspeed.app" and req.headers["authorization"] == "Bearer lsx"
        after = int(req.url.params["after"])
        rows = products if req.url.path.endswith("/products") else inventory
        if after == 0:
            return httpx.Response(200, json={"data": rows, "version": {"min": 1, "max": 9}})
        return httpx.Response(200, json={"data": [], "version": {"min": 9, "max": 9}})
    monkeypatch.setattr(pos, "transport", httpx.MockTransport(handler))
    assert pos.fetch_lightspeed({"domain_prefix": "riverside", "access_token": "lsx", "outlet_id": "O1"})["count"] == 2


def test_pos_datasource_api(admin, monkeypatch):
    monkeypatch.setattr(pos, "transport", httpx.MockTransport(lambda r: httpx.Response(200, json={"objects": SQUARE})))
    assert admin.post("/api/v1/datasources", json={"name": "Till", "kind": "square", "config": {}}).status_code == 422
    r = admin.post("/api/v1/datasources", json={"name": "Till", "kind": "square", "config": {"access_token": "EAAA-secret"},
                                                 "refresh_seconds": 60})
    assert r.status_code == 201, r.text
    ds = r.json()
    assert ds["config"]["access_token"] == "********"
    got = admin.get(f"/api/v1/datasources/{ds['id']}?refresh=true").json()
    assert got["last_error"] is None and len(got["data"]["rows"]) == 4
