"""Ayarlar. Hepsi ortam değişkeniyle değiştirilebilir; API anahtarı burada tutulmaz."""
import os

MODEL = os.environ.get("KUZEY_MODEL", "claude-opus-5-6")
SQL_EFFORT = os.environ.get("KUZEY_SQL_EFFORT", "medium")
ANSWER_EFFORT = "low"

MAX_SQL_ATTEMPTS = 3        # ilk deneme + en çok 2 düzeltme
QUERY_TIMEOUT_S = 5.0
MAX_ROWS = 200              # kullanıcıya / results.json'a dönen üst sınır
MAX_ROWS_IN_PROMPT = 50     # özetleyici modele giden üst sınır
MAX_CELL_CHARS = 500
MAX_QUESTION_CHARS = 2000

# USD / 1M token: (girdi, çıktı, önbellek okuma). Önbellek yazma = girdi x 1.25.
PRICES = {
    "claude-opus-5-6": (4.00, 20.00, 0.20),
    "claude-sonnet-5-6": (2.00, 10.00, 0.10),
}
