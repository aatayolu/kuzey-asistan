"""Gold SQL'leri SQL kullanmadan, düz Python ile yeniden hesaplar (aynı hatayı iki kez yapmamak için)."""
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from kuzey.text import fold

GOLD = {c["id"]: c.get("gold_sql") for c in
        json.loads((Path(__file__).parent.parent / "eval" / "gold.json").read_text(encoding="utf-8"))}


@pytest.fixture(scope="module")
def data(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    tables = {t: conn.execute(f"SELECT * FROM {t}").fetchall()
              for t in ("categories", "customers", "products", "orders", "order_items", "returns")}
    tables["gold"] = lambda case_id: [tuple(r) for r in conn.execute(GOLD[case_id])]
    return tables


def local(order):
    return datetime.fromisoformat(order["order_ts"]) + timedelta(hours=3)


def lines(data):
    """(sipariş, kalem, tutar) - iptaller hariç."""
    orders = {o["order_id"]: o for o in data["orders"] if o["status"] != "cancelled"}
    for i in data["order_items"]:
        if i["order_id"] in orders:
            yield orders[i["order_id"]], i, i["quantity"] * i["unit_price"] - i["discount_amount"]


def test_revenue_net_and_months(data):
    refund, months, net = Counter(), Counter(), 0
    for r in data["returns"]:
        refund[r["order_item_id"]] += r["refund_amount"]
    for order, item, amount in lines(data):
        if local(order).year == 2025:
            months[f"{local(order):%Y-%m}"] += amount
            net += amount - refund[item["order_item_id"]]
    assert data["gold"]("V3")[0][0] == pytest.approx(sum(months.values()), abs=0.01)
    assert data["gold"]("T5")[0][0] == pytest.approx(net, abs=0.01)
    assert dict(data["gold"]("V6")) == pytest.approx(dict(months), abs=0.01)


def test_return_rate_by_root_category(data):
    parent = {c["category_id"]: c["parent_id"] for c in data["categories"]}
    names = {c["category_id"]: c["name"] for c in data["categories"]}
    category = {p["product_id"]: p["category_id"] for p in data["products"]}

    def root(cid):
        while parent[cid]:
            cid = parent[cid]
        return names[cid]
    sold, returned, item_root = Counter(), Counter(), {}
    for _, item, _ in lines(data):
        item_root[item["order_item_id"]] = root(category[item["product_id"]])
        sold[item_root[item["order_item_id"]]] += item["quantity"]
    for r in data["returns"]:
        returned[item_root[r["order_item_id"]]] += r["quantity"]
    name, rate = max(((n, 100 * returned[n] / sold[n]) for n in sold), key=lambda x: x[1])
    assert data["gold"]("T9") == [(name, pytest.approx(rate, abs=0.01))]


def test_customer_counts(data):
    active = {c["customer_id"] for c in data["customers"] if not c["is_deleted"]}
    per_customer = defaultdict(int)
    for o in data["orders"]:
        if o["status"] != "cancelled" and local(o).year == 2025 and o["customer_id"] in active:
            per_customer[o["customer_id"]] += 1
    assert data["gold"]("T14") == [(sum(n >= 5 for n in per_customer.values()),)]
    cities = Counter(fold(c["city"]) for c in data["customers"] if c["city"] and not c["is_deleted"])
    assert data["gold"]("T3") == [(cities["istanbul"],)]
    third = cities.most_common(3)[-1][1]  # üçüncülükte eşitlik varsa hepsi beklenir
    assert [n for _, n in data["gold"]("T4")] == sorted((n for n in cities.values() if n >= third), reverse=True)
