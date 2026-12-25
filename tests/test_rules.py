"""İş kuralı denetimi: ölçümde görülen hatalı sorgular uyarı verir, doğru sorgular vermez."""
import json
from pathlib import Path

import pytest

from kuzey.rules import rule_warnings

REVENUE = "SUM(oi.quantity * oi.unit_price - oi.discount_amount)"


@pytest.mark.parametrize("sql,expected", [
    (f"SELECT {REVENUE} FROM orders o JOIN customers c USING(customer_id) WHERE c.is_deleted = 0", "geçmiş siparişleri"),
    ("SELECT COUNT(DISTINCT o.customer_id) FROM orders o", "is_deleted = 0 koşulu yok"),
    ("SELECT SUM(o.shipping_fee) FROM orders o JOIN order_items oi USING(order_id)", "shipping_fee"),
    ("SELECT 1 FROM order_items oi LEFT JOIN orders o ON o.order_id = oi.order_id AND o.status <> 'cancelled'", "LEFT JOIN"),
    (f"SELECT {REVENUE} - SUM(r.refund_amount) FROM order_items oi LEFT JOIN returns r USING(order_item_id)", "returns"),
    ("SELECT COUNT(*) FROM orders WHERE strftime('%Y-%m', order_ts) = '2025-03'", "UTC"),
])
def test_known_mistakes_are_flagged(sql, expected):
    assert any(expected in w for w in rule_warnings(sql))


def test_correct_queries_are_mostly_silent():
    gold = json.loads((Path(__file__).parent.parent / "eval" / "gold.json").read_text(encoding="utf-8"))
    flagged = {c["id"] for c in gold if c["type"] == "sql" and rule_warnings(c["gold_sql"])}
    assert flagged <= {"T12"}  # kargo ve ciroyu ayrı alt sorgularda toplayan doğru sorgu
