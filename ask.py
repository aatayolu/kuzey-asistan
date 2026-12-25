#!/usr/bin/env python3
"""Kuzey Market veri asistanı: komut satırı arayüzü."""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from kuzey import config
from kuzey.assistant import Assistant
from kuzey.llm import ClaudeLLM, LLMSetupError


def run_batch(assistant: Assistant, items: list, workers: int) -> list:
    """Soruları paralel çalıştırır, girdi sırasını korur."""
    def one(item):
        answer = assistant.ask(str(item.get("question") or ""))
        print(f"  {item.get('id')}: {answer.action} ({answer.seconds:.1f} sn)", file=sys.stderr)
        return answer
    if not items:
        return []
    # İlk soru tek başına: anahtar hatası hemen görülür, prompt önbelleği de ısınır.
    first = one(items[0])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [first, *pool.map(one, items[1:])]


def write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def result_record(item: dict, a) -> dict:
    return {"id": item.get("id"), "question": item.get("question"), "sql": a.sql, "rows": a.rows, "answer": a.answer}


def metric_record(item: dict, a, model: str) -> dict:
    return {"id": item.get("id"), "action": a.action, "seconds": round(a.seconds, 2), "attempts": a.attempts,
            "cost_usd": a.usage.cost_usd(model), "usage": vars(a.usage), "errors": a.errors,
            "answer_fallback": a.answer_fallback}


def chat(assistant: Assistant) -> None:
    print("Kuzey Market veri asistanı. Çıkmak için 'çık' yazın.")
    pending = None  # netleştirme bekleyen soru
    while True:
        try:
            text = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if text.lower() in {"çık", "cik", "exit", "quit"}:
            return
        if not text:
            continue
        question = f"{pending}\nNetleştirme: {text}" if pending else text
        answer = assistant.ask(question)
        print(answer.answer)
        pending = question if answer.action == "clarify" else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Veritabanına Türkçe soru sorun.")
    parser.add_argument("--db", required=True, help="SQLite veritabanı yolu")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--question", help="Tek soru")
    mode.add_argument("--batch", help="id ve question alanlı JSON listesi")
    mode.add_argument("--chat", action="store_true", help="Sohbet modu")
    parser.add_argument("--out", help="Toplu modda sonuç dosyası")
    parser.add_argument("--metrics", help="Toplu modda gecikme/maliyet dosyası (isteğe bağlı)")
    parser.add_argument("--workers", type=int, default=4, help="Toplu modda eşzamanlı soru sayısı")
    parser.add_argument("--show-sql", action="store_true", help="Tek soruda SQL'i de yazdır")
    args = parser.parse_args()
    if args.batch and not args.out:
        parser.error("--batch ile birlikte --out gerekli")
    for stream in (sys.stdout, sys.stderr):  # Windows konsolunda Türkçe karakterler
        stream.reconfigure(encoding="utf-8")

    try:
        assistant = Assistant(args.db, ClaudeLLM())
        if args.batch:
            with open(args.batch, encoding="utf-8-sig") as f:
                items = json.load(f)
            answers = run_batch(assistant, items, max(1, args.workers))
            write_json(args.out, [result_record(i, a) for i, a in zip(items, answers)])
            if args.metrics:
                write_json(args.metrics, [metric_record(i, a, config.MODEL) for i, a in zip(items, answers)])
        elif args.chat:
            chat(assistant)
        else:
            answer = assistant.ask(args.question)
            print(answer.answer)
            if args.show_sql:
                print(f"\nSQL: {answer.sql}\nSüre: {answer.seconds:.1f} sn, maliyet: "
                      f"${answer.usage.cost_usd(config.MODEL) or 0:.4f}")
    except (LLMSetupError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
