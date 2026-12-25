"""Türkçe metin ve sayı yardımcıları."""
import re
import unicodedata

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")


def fold(text: str) -> str:
    """Büyük/küçük harf, Türkçe karakter ve boşluk farklarını yok eder ('  İZMİR' -> 'izmir').

    Yalnızca Python tarafında eşleştirme için kullanılır. SQL'e özel fonksiyon eklenmez;
    böylece üretilen SQL standart SQLite'ta da aynen çalışır.
    """
    text = unicodedata.normalize("NFKD", text.replace("ı", "i").replace("I", "i").lower())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def redact_emails(value):
    return EMAIL_RE.sub("[e-posta gizlendi]", value) if isinstance(value, str) else value


def format_number(value) -> str:
    """1234567.5 -> '1.234.567,50'; tam sayılar ondalıksız."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    raw = f"{value:,}" if isinstance(value, int) else f"{value:,.2f}"
    return raw.translate(str.maketrans(",.", ".,"))


def _readings(token: str) -> set[float]:
    """Bir sayının Türkçe (1.234,5) ve İngilizce/SQL (1234.5) okunuşları."""
    out = set()
    for candidate in (token.replace(".", "").replace(",", "."), token.replace(",", "")):
        try:
            out.add(float(candidate))
        except ValueError:
            pass
    return out


def unsupported_numbers(answer: str, rows, *contexts: str) -> list[str]:
    """Cevapta geçen ama sorgu sonucunda ya da bağlamda bulunmayan sayılar.

    Yuvarlama (0-2 hane) ve oran -> yüzde (x100) dönüşümü kabul edilir. Liste sırası ve
    satır adedi için satır sayısına kadar olan tam sayılar da serbesttir.
    """
    answer = DATE_RE.sub(r"\1 \2 \3", answer)  # 01.01.2025 tek bir sayı değil, üç parçadır
    allowed = {float(i) for i in range(len(rows) + 1)}
    texts = list(contexts)
    for row in rows:
        for cell in row:
            if isinstance(cell, (int, float)):
                for x in (abs(cell), abs(cell) * 100):
                    allowed |= {round(x, k) for k in (0, 1, 2)}
            elif cell is not None:
                texts.append(str(cell))
    for text in texts:
        for token in NUMBER_RE.findall(text):
            allowed |= _readings(token)
        # '2025-03' gibi değerlerin parçaları NUMBER_RE ile zaten ayrı ayrı gelir.
    return [t for t in NUMBER_RE.findall(answer)
            if not any(abs(r - a) < 0.0051 for r in _readings(t) for a in allowed)]
