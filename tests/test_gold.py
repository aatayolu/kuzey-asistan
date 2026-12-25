"""Test setinin kendisini doğrular: gold SQL'ler ve prompt örnekleri çalışıyor, sızıntı yok, V cevapları tutuyor."""
import json
from pathlib import Path

import pytest

from kuzey.context import EXAMPLES
from kuzey.database import GuardedDatabase
from kuzey.text import fold
from run_eval import rows_match

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8"))
SQL_CASES = [c for c in CASES if c["type"] == "sql"]


@pytest.mark.parametrize("sql", [c["gold_sql"] for c in SQL_CASES] + [e["sql"] for e in EXAMPLES])
def test_gold_and_example_sql_run_under_guard(db_path, sql):
    rows = GuardedDatabase(db_path).run(sql).rows
    assert not rows or rows[0][-1] is not None


def test_no_leakage_between_examples_and_test_set():
    assert not {fold(e["question"]) for e in EXAMPLES} & {fold(c["question"]) for c in CASES}


@pytest.mark.skipif(not (ROOT / "ecommerce_dev.db").exists() or not (ROOT / "sample_questions.json").exists(),
                    reason="Case dosyaları repoda değil; kök dizine kopyalanınca çalışır")
def test_gold_matches_provided_answers():
    path = str(ROOT / "ecommerce_dev.db")
    db = GuardedDatabase(path)
    gold = {c["id"]: c["gold_sql"] for c in SQL_CASES}
    samples = json.loads((ROOT / "sample_questions.json").read_text(encoding="utf-8"))
    for s in samples:
        if "expected_rows" in s:
            assert rows_match(s["expected_rows"], db.run(gold[s["id"]]).rows, strict=True), s["id"]
