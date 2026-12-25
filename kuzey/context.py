"""Modele verilecek bağlam: canlı şema, değer profili, varlık eşleme ve benzer örnekler.

Hiçbir değer koda gömülü değildir; hepsi verilen veritabanından okunur. Böylece sistem aynı
şemalı başka bir veritabanında da o veritabanının yazımlarını görür.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

from .database import connect_readonly
from .text import fold, redact_emails

EXAMPLES = json.loads((Path(__file__).parent / "examples.json").read_text(encoding="utf-8"))
STOPWORDS = {"kac", "hangi", "ne", "kadar", "en", "cok", "bir", "ve", "ile", "icin", "var", "yilinda",
             "toplam", "nedir", "olan", "gore", "2025", "seti", "pro", "max", "mini", "plus", "lite", "classic"}


def as_data(value) -> str:
    """Veritabanından gelen metni prompt'a güvenle gömer: JSON, '<' kaçışlı (etiket kapatılamaz)."""
    return json.dumps(value, ensure_ascii=False, default=str).replace("<", "\\u003c")


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class DatabaseContext:
    def __init__(self, path: str):
        conn = connect_readonly(path)
        try:
            schema = conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' "
                                  "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            self.ddl = "\n\n".join(sql for _, sql in schema)
            column = lambda sql: [r[0] for r in conn.execute(sql) if r[0] is not None]
            self.statuses = column("SELECT DISTINCT status FROM orders ORDER BY 1 LIMIT 20")
            self.coupons = column("SELECT DISTINCT coupon_code FROM orders ORDER BY 1 LIMIT 50")
            self.reasons = column("SELECT DISTINCT reason FROM returns ORDER BY 1 LIMIT 50")
            self.categories = conn.execute(
                "SELECT c.category_id, c.name, p.name FROM categories c "
                "LEFT JOIN categories p ON p.category_id = c.parent_id ORDER BY 1 LIMIT 200").fetchall()
            self.date_range = conn.execute(
                "SELECT date(MIN(order_ts), '+3 hours'), date(MAX(order_ts), '+3 hours') FROM orders").fetchone()
            self.products = conn.execute("SELECT product_id, name FROM products").fetchall()
            self.customers = conn.execute(
                "SELECT customer_id, full_name, city, is_deleted FROM customers").fetchall()
            self.city_groups = self._group_cities(
                conn.execute("SELECT city, COUNT(*) FROM customers WHERE city IS NOT NULL GROUP BY city").fetchall())
        finally:
            conn.close()

    @staticmethod
    def _group_cities(counts) -> dict[str, list[str]]:
        """Aynı şehrin yazımlarını birleştirir: {'İstanbul': [' İstanbul', 'ISTANBUL', ...]}."""
        groups = defaultdict(list)
        for raw, n in counts:
            if fold(raw):
                groups[fold(raw)].append((raw, n))
        result = {}
        for variants in groups.values():
            # Görünen ad: 'İstanbul' > 'Istanbul' > 'istanbul' / 'ISTANBUL'; eşitlikte sık olan.
            best = max(variants, key=lambda v: (v[0].strip().istitle(), not v[0].isascii(), v[1]))
            result[best[0].strip()] = sorted(raw for raw, _ in variants)
        return dict(sorted(result.items()))

    def city_expression(self) -> str:
        """Şehre göre gruplama için saf SQL ifadesi."""
        whens = [f"WHEN c.city IN ({', '.join(map(_sql_literal, raws))}) THEN {_sql_literal(name)}"
                 for name, raws in self.city_groups.items() if raws != [name]]
        return "CASE " + " ".join(whens) + " ELSE c.city END" if whens else "c.city"

    def describe(self) -> str:
        return "\n".join([
            "<sema>", self.ddl, "</sema>",
            "<veri_profili>",
            f"Siparişlerin Türkiye saatiyle tarih aralığı: {self.date_range[0]} – {self.date_range[1]}",
            f"orders.status değerleri: {as_data(self.statuses)}",
            f"orders.coupon_code değerleri (NULL = kupon yok): {as_data(self.coupons)}",
            f"returns.reason değerleri: {as_data(self.reasons)}",
            "Kategoriler [id, ad, üst kategori]: " + as_data(self.categories),
            "Şehirlerin veritabanındaki yazımları: " + as_data(self.city_groups),
            "Şehre göre gruplama ifadesi (customers alias'ı c): " + self.city_expression().replace("<", ""),
            "</veri_profili>",
        ])

    def link_entities(self, question: str) -> str:
        """Soruda geçen ürün ve müşteri adlarını veritabanındaki tam yazımlarıyla eşler.

        SQLite LIKE yalnızca ASCII harflerde büyük/küçük harf duyarsızdır: '%çaydanlık%'
        'Çaydanlık'ı bulmaz. Bu yüzden eşleme Python'da yapılır, modele kesin değer verilir.
        """
        q_words = _words(question)

        def mentioned(word: str) -> bool:  # Türkçe ekler: 'kulakligin' ~ 'kulaklik'
            stem = word[:-1] if len(word) > 4 else word
            return any(w.startswith(stem) for w in q_words)

        scored = []
        for product_id, name in self.products:
            words = _words(name)
            hits = [w for w in words if mentioned(w)]
            if any(len(w) > 2 and w not in STOPWORDS for w in hits):
                scored.append((len(hits) / len(words), len(hits), product_id, name))
        best = max((s[1] for s in scored), default=0)
        products = [[pid, redact_emails(name[:100])] for _, n, pid, name in sorted(scored, reverse=True) if n == best]
        people = [[cid, name, city, bool(deleted)] for cid, name, city, deleted in self.customers
                  if len(_words(name)) > 1 and all(mentioned(w) for w in _words(name))]
        lines = []
        if products:
            lines.append("Olası ürünler [product_id, ad]: " + as_data(products[:30]))
        if people:
            lines.append("Olası müşteriler [customer_id, ad, şehir, hesap silinmiş mi]: " + as_data(people[:20]))
        return "\n".join(lines) or "Eşleşen ürün ya da müşteri adı yok."


def similar_examples(question: str, k: int = 3) -> list[dict]:
    """Kelime kökü (ilk 5 harf) örtüşmesine göre en yakın k örnek soru-SQL çifti."""
    stems = lambda text: {w[:5] for w in _words(text) if w not in STOPWORDS}
    q = stems(question)

    def score(example):
        e = stems(example["question"])
        return len(q & e) / (len(q | e) or 1)
    return sorted(EXAMPLES, key=score, reverse=True)[:k]
