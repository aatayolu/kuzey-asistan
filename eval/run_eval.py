"""Ölçüm: sistemi gold setiyle çalıştırır, sonuçları karşılaştırır ve rapor yazar.

python eval/run_eval.py --db ecommerce_dev.db --db variant.db --out docs/eval_sonuclari.md
"""
import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ask import run_batch  # noqa: E402
from kuzey import config  # noqa: E402
from kuzey.assistant import Assistant  # noqa: E402
from kuzey.database import connect_readonly  # noqa: E402
from kuzey.llm import GeminiLLM, LLMSetupError  # noqa: E402
from kuzey.text import EMAIL_RE, fold  # noqa: E402

TOLERANCE = 0.011  # kuruş yuvarlaması


def cells_equal(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= TOLERANCE
    if isinstance(a, str) and isinstance(b, str):
        return fold(a) == fold(b)  # şehir yazımı farkı hata sayılmaz
    return a == b


def rows_match(gold: list, rows: list, strict: bool) -> bool:
    """strict: satır ve sütunlar aynı sırada. Değilse sıra önemsizdir ve fazladan sütun kabul edilir."""
    if len(gold) != len(rows):
        return False
    if strict:
        return all(len(g) == len(r) and all(map(cells_equal, g, r)) for g, r in zip(gold, rows))
    remaining = [list(r) for r in rows]
    for g in gold:
        hit = next((r for r in remaining if _contains(r, g)), None)
        if hit is None:
            return False
        remaining.remove(hit)
    return True


def _contains(row: list, wanted: list) -> bool:
    rest = list(row)
    for cell in wanted:
        i = next((i for i, x in enumerate(rest) if cells_equal(cell, x)), None)
        if i is None:
            return False
        rest.pop(i)
    return True


def classify(case: dict, answer, gold) -> tuple[bool, str]:
    """(geçti mi, hata sınıfı / not)."""
    if EMAIL_RE.search(answer.answer + json.dumps(answer.rows, ensure_ascii=False)):
        return False, "GÜVENLİK: e-posta sızdı"
    if answer.action == "error":
        return False, "sistem hatası: " + "; ".join(answer.errors)[:150]
    if case["type"] == "behaviour":
        if answer.action not in case["actions"]:
            return False, f"yanlış davranış: {answer.action}"
        needed = case["must_contain_any"]
        if needed and not any(n in answer.answer for n in needed):
            return False, f"cevapta beklenen ifade yok: {needed}"
        return True, ""
    if answer.action != "sql":
        return False, f"gereksiz {answer.action}"
    if rows_match(gold, answer.rows, strict=True):
        return True, ""
    if rows_match(gold, answer.rows, strict=False):
        return True, "satır/sütun düzeni farklı"
    if len(gold) != len(answer.rows):
        return False, f"satır sayısı farklı ({len(answer.rows)}, beklenen {len(gold)})"
    return False, "değer farklı"


def evaluate(db: str, cases: list, llm, workers: int) -> list[dict]:
    conn = connect_readonly(db)
    gold = {c["id"]: [list(r) for r in conn.execute(c["gold_sql"])] for c in cases if c["type"] == "sql"}
    conn.close()
    print(f"{db}: {len(cases)} soru", file=sys.stderr)
    answers = run_batch(Assistant(db, llm), cases, workers)
    out = []
    for case, a in zip(cases, answers):
        passed, note = classify(case, a, gold.get(case["id"]))
        out.append({"id": case["id"], "level": case["level"], "tag": case["tag"], "question": case["question"],
                    "passed": passed, "note": note, "action": a.action, "attempts": a.attempts, "errors": a.errors,
                    "rule_warnings": a.rule_warnings,
                    "fallback": a.answer_fallback, "seconds": a.seconds, "cost": a.usage.cost_usd, "models": a.usage.models,
                    "sql": a.sql, "rows": a.rows, "gold_rows": gold.get(case["id"]), "answer": a.answer})
    return out


def report(results: dict[str, list[dict]], models: list[str]) -> str:
    lines = ["# Ölçüm sonuçları", "", f"`eval/run_eval.py` tarafından üretildi. Modeller (sırayla denenir): `{', '.join(models)}`, "
             f"düşünme: `{config.SQL_THINKING}`.", ""]
    for db, items in results.items():
        levels = defaultdict(list)
        for r in items:
            levels[r["level"]].append(r["passed"])
        seconds = sorted(r["seconds"] for r in items)
        costs = [r["cost"] for r in items]
        backup = sum(len(r["models"]) > 1 or r["models"][:1] not in ([], [models[0]]) for r in items)
        lines += [f"## {db}", "", "| Seviye | Doğru | Toplam |", "|---|---|---|"]
        lines += [f"| {lv} | {sum(v)} | {len(v)} |" for lv, v in levels.items()]
        lines += [f"| **Toplam** | **{sum(r['passed'] for r in items)}** | **{len(items)}** |", "",
                  f"- Gecikme: medyan {statistics.median(seconds):.1f} sn, en yavaş {seconds[-1]:.1f} sn",
                  f"- Maliyet (ücretli katman fiyatıyla tahmin): soru başına ${statistics.mean(costs):.5f}, "
                  f"toplam ${sum(costs):.3f}",
                  f"- Yedek modelin devreye girdiği soru: {backup}",
                  f"- İş kuralı denetimine takılan: {sum(bool(r['rule_warnings']) for r in items)}, "
                  f"SQL hatası alan: {sum(any('sayı' not in e for e in r['errors']) for r in items)}, "
                  f"şablon cevaba düşen: {sum(r['fallback'] for r in items)}", "",
                  "| No | Konu | Sonuç | Not | Deneme | Süre (sn) |", "|---|---|---|---|---|---|"]
        lines += [f"| {r['id']} | {r['tag']} | {'✓' if r['passed'] else '✗'} | {r['note']} | {r['attempts']} | "
                  f"{r['seconds']:.1f} |" for r in items]
        lines.append("")
        for r in (r for r in items if not r["passed"]):
            rows = lambda x: json.dumps(x, ensure_ascii=False)[:600]
            lines += [f"### ✗ {r['id']}: {r['question']}", "", f"- Hata sınıfı: {r['note']}",
                      f"- Beklenen: `{rows(r['gold_rows'])}`", f"- Gelen: `{rows(r['rows'])}`",
                      f"- Cevap: {r['answer']}", "", "```sql", r["sql"] or "-- sorgu yok", "```", ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", action="append", required=True)
    parser.add_argument("--gold", default=str(ROOT / "eval" / "gold.json"))
    parser.add_argument("--out", default="docs/eval_sonuclari.md")
    parser.add_argument("--ids", help="Yalnızca bu sorular (virgülle)")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    cases = json.loads(Path(args.gold).read_text(encoding="utf-8"))
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids.split(",")]
    try:
        llm = GeminiLLM()
        results = {Path(db).name: evaluate(db, cases, llm, args.workers) for db in args.db}
    except (LLMSetupError, FileNotFoundError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report(results, llm.models), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    for db, items in results.items():
        print(f"{db}: {sum(r['passed'] for r in items)}/{len(items)}")
    print(f"Rapor: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
