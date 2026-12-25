"""Ayarlar. Hepsi ortam değişkeniyle değiştirilebilir; API anahtarı burada tutulmaz."""
import os

# İlk model kullanılır; yoğunluk ya da kota sorununda sıradakine geçilir.
MODELS = os.environ.get("KUZEY_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",")
SQL_THINKING = os.environ.get("KUZEY_SQL_THINKING", "medium")   # minimal | low | medium | high
ANSWER_THINKING = "minimal"
LLM_TIMEOUT_S = 60
LLM_RETRIES = 4

MAX_SQL_ATTEMPTS = 3        # ilk deneme + en çok 2 düzeltme
QUERY_TIMEOUT_S = 5.0
MAX_ROWS = 200              # kullanıcıya / results.json'a dönen üst sınır
MAX_ROWS_IN_PROMPT = 50     # özetleyici modele giden üst sınır
MAX_CELL_CHARS = 500
MAX_QUESTION_CHARS = 2000

# USD / 1M token: (girdi, çıktı, önbellek okuma). Aralık 2026, ücretli katman; ücretsiz katmanda 0.
# Üçüncü taraf fiyat listelerinden alındı; kesin değer için https://ai.google.dev/pricing
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.03),
    "gemini-3.1-flash-lite": (0.25, 1.50, 0.025),
}
